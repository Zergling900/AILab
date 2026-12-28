//! A single private child process. Web content never gets a command launcher.
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{
    atomic::{AtomicU64, Ordering},
    Arc, Mutex,
};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, Manager};
use tokio::sync::oneshot;
type Answer = Result<Value, String>;
type Pending = HashMap<u64, oneshot::Sender<Answer>>;

#[derive(Default)]
struct State {
    pending: Pending,
    failure: Option<String>,
    running: HashSet<String>,
    terminals: HashSet<String>,
    setting_up: bool,
}
pub struct Broker {
    inner: Arc<Mutex<State>>,
    input: Mutex<Option<ChildStdin>>,
    child: Mutex<Option<Child>>,
    next: AtomicU64,
}
fn request(id: u64, method: &str, params: &Value) -> Result<Vec<u8>, String> {
    // The broker alone owns shutdown. One request is exactly one bounded UTF-8 line.
    if method == "shutdown" {
        return Err("请求无效。".into());
    }
    let mut raw = serde_json::to_vec(&json!({"id":id,"method":method,"params":params}))
        .map_err(|e| e.to_string())?;
    if raw.len() > 1_990_000 {
        return Err("请求过大。".into());
    }
    raw.push(b'\n');
    Ok(raw)
}

fn windows_engine(resources: &std::path::Path) -> Command {
    // Never search PATH or the project for a packaged interpreter.
    let runtime = resources.join("engine");
    let mut command = Command::new(runtime.join("python.exe"));
    command
        .args(["-I", "-B", "-X", "utf8"])
        .arg(runtime.join("entry.pyc"))
        .current_dir(runtime);
    command
}

fn engine(app: &AppHandle) -> std::io::Result<Child> {
    let resources = app.path().resource_dir().map_err(std::io::Error::other)?;
    let mut cmd = if cfg!(debug_assertions) {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .unwrap();
        let venv = root.join(if cfg!(windows) {
            ".local/venv/Scripts/python.exe"
        } else {
            ".local/venv/bin/python3"
        });
        let mut command = if venv.exists() {
            Command::new(venv)
        } else {
            Command::new(if cfg!(windows) {
                "python.exe"
            } else {
                "python3"
            })
        };
        command.arg(root.join("engine/entry.py"));
        if std::env::var_os("AILAB3_HOME").is_none() {
            command.env("AILAB3_HOME", root.join(".local/dev-data"));
        }
        command
    } else if cfg!(windows) {
        windows_engine(&resources)
    } else {
        Command::new(resources.join("engine/ailab-engine"))
    };
    // A preview can be launched from Finder next to the normal app. Keep its
    // DB separate, just as the CLI test environment and development build do.
    if let Some(root) = crate::preview_root(app).map_err(std::io::Error::other)? {
        cmd.env("AILAB3_HOME", root);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW, retain the two JSON pipes.
    }
    #[cfg(not(windows))]
    {
        let mut paths = vec![
            std::path::PathBuf::from("/opt/homebrew/bin"),
            "/usr/local/bin".into(),
            "/usr/bin".into(),
            "/bin".into(),
        ];
        if let Some(ospath) = std::env::var_os("PATH") {
            paths.extend(std::env::split_paths(&ospath));
        }
        if let Ok(path) = std::env::join_paths(paths) {
            cmd.env("PATH", path);
        }
    }
    cmd.env_remove("PYTHONHOME")
        .env_remove("PYTHONPATH")
        .env("PYTHONUTF8", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
}
impl Broker {
    pub fn new(app: &AppHandle) -> Self {
        let this = Self {
            inner: Default::default(),
            input: Default::default(),
            child: Default::default(),
            next: AtomicU64::new(1),
        };
        let mut p = match engine(app) {
            Ok(v) => v,
            Err(e) => {
                this.inner.lock().unwrap().failure = Some(format!("研究引擎未启动。{e}"));
                return this;
            }
        };
        let out = p.stdout.take().unwrap();
        *this.input.lock().unwrap() = p.stdin.take();
        *this.child.lock().unwrap() = Some(p);
        let state = this.inner.clone();
        let handle = app.clone();
        std::thread::spawn(move || {
            let mut reason = "研究引擎已断开，请退出后重新打开。".to_string();
            for line in BufReader::new(out).lines().map_while(Result::ok) {
                let Ok(mut msg) = serde_json::from_str::<Value>(&line) else {
                    continue;
                };
                if msg["fatal"] == true {
                    reason = msg["error"]
                        .as_str()
                        .unwrap_or("无法打开数据目录。")
                        .to_owned();
                    break;
                }
                if let Some(id) = msg["id"].as_u64() {
                    let sender = state.lock().unwrap().pending.remove(&id);
                    if let Some(tx) = sender {
                        let result = if let Some(e) = msg["error"].as_str() {
                            Err(e.to_string())
                        } else {
                            Ok(msg["value"].take())
                        };
                        let _ = tx.send(result);
                    }
                } else if let Some(kind) = msg["event"].as_str() {
                    if kind == "setup-activity" {
                        state.lock().unwrap().setting_up = msg["payload"]["busy"] == true;
                    }
                    if let Some(t) = msg["payload"]["topic"].as_str() {
                        if kind == "sync" && msg["payload"]["complete"] == true {
                            state.lock().unwrap().running.remove(t);
                        }
                        if kind == "pty-exit" {
                            state.lock().unwrap().terminals.remove(t);
                        }
                    }
                    let _ = handle.emit("engine-event", &msg);
                }
            }
            let pending = {
                let mut s = state.lock().unwrap();
                s.failure = Some(reason.clone());
                s.running.clear();
                s.terminals.clear();
                s.setting_up = false;
                std::mem::take(&mut s.pending)
            };
            for (_, tx) in pending {
                let _ = tx.send(Err(reason.clone()));
            }
            let _ = handle.emit("engine-down", reason);
        });
        this
    }
    pub fn busy(&self) -> bool {
        let state = self.inner.lock().unwrap();
        state.setting_up || !state.running.is_empty() || !state.terminals.is_empty()
    }
    pub async fn call(&self, method: String, params: Value) -> Answer {
        let id = self.next.fetch_add(1, Ordering::Relaxed);
        let (tx, rx) = oneshot::channel();
        let topic = params["topic"].as_str().unwrap_or("").to_string();
        let raw = request(id, &method, &params)?;
        let (job, terminal) = {
            let mut s = self.inner.lock().unwrap();
            if let Some(f) = &s.failure {
                return Err(f.clone());
            }
            let job = method == "send" && params["note"] != true && s.running.insert(topic.clone());
            let terminal = method == "term.open" && s.terminals.insert(topic.clone());
            s.pending.insert(id, tx);
            (job, terminal)
        };
        let written = self
            .input
            .lock()
            .unwrap()
            .as_mut()
            .is_some_and(|pipe| pipe.write_all(&raw).is_ok());
        let result = if !written {
            Err("研究引擎已关闭。".into())
        } else {
            match tokio::time::timeout(
                Duration::from_secs(
                    if method.starts_with("legacy.") || method.starts_with("import.") {
                        900
                    } else {
                        100
                    },
                ),
                rx,
            )
            .await
            {
                Ok(Ok(result)) => result,
                _ => Err("操作超时。请刷新状态确认结果，避免重复提交。".into()),
            }
        };
        if result.is_err() {
            let mut s = self.inner.lock().unwrap();
            s.pending.remove(&id);
            if job {
                s.running.remove(&topic);
            }
            if terminal {
                s.terminals.remove(&topic);
            }
        }
        result
    }
    pub fn shutdown(&self) {
        if let Some(mut pipe) = self.input.lock().unwrap().take() {
            let _ = pipe.write_all(b"{\"method\":\"shutdown\"}\n");
        }
        if let Some(mut p) = self.child.lock().unwrap().take() {
            let start = Instant::now();
            while start.elapsed() < Duration::from_secs(5) {
                if !matches!(p.try_wait(), Ok(None)) {
                    return;
                }
                std::thread::sleep(Duration::from_millis(40));
            }
            let _ = p.kill();
            let _ = p.wait();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn windows_runtime_arguments_are_paths_not_shell_text() {
        let root = std::path::Path::new("资料 & Tools/AILab");
        let cmd = windows_engine(root);
        let runtime = root.join("engine");
        assert_eq!(cmd.get_program(), runtime.join("python.exe"));
        assert_eq!(cmd.get_current_dir(), Some(runtime.as_path()));
        let args: Vec<_> = cmd.get_args().collect();
        assert_eq!(args[..4], ["-I", "-B", "-X", "utf8"]);
        assert_eq!(args[4], runtime.join("entry.pyc"));
        assert_eq!(args.len(), 5);
    }

    #[test]
    fn multiline_unicode_is_one_protocol_record() {
        let data = json!({"body":"记录\n{\"method\":\"shutdown\"}\r\nΔE"});
        let raw = request(72, "send", &data).unwrap();
        assert_eq!(raw.last(), Some(&b'\n'));
        assert_eq!(raw.iter().filter(|&&b| b == b'\n').count(), 1);
        assert_eq!(
            serde_json::from_slice::<Value>(&raw).unwrap(),
            json!({"id":72,"method":"send","params":data})
        );
    }

    #[test]
    fn reject_external_shutdown_and_oversize_utf8_before_sending() {
        assert!(request(1, "shutdown", &Value::Null).is_err());
        assert!(request(2, "send", &json!({"body":"大".repeat(665_000)})).is_err());
        assert!(request(3, "send", &json!({"body":"a".repeat(665_000)})).is_ok());
    }
}
