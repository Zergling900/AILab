#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
mod broker;
mod typography;
use broker::Broker;
use serde_json::Value;
use std::sync::atomic::{AtomicBool, Ordering};
#[cfg(target_os = "macos")]
use tauri::menu::{PredefinedMenuItem as Native, Submenu};
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    AppHandle, Emitter, Manager, RunEvent, State, WindowEvent,
};

fn show(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.unminimize();
        let _ = win.set_focus();
    }
}

#[tauri::command]
async fn rpc(state: State<'_, Broker>, method: String, params: Value) -> Result<Value, String> {
    state.call(method, params).await
}
static EXIT: AtomicBool = AtomicBool::new(false);
static TRAY: AtomicBool = AtomicBool::new(false);
#[tauri::command]
fn confirm_quit(app: AppHandle) {
    EXIT.store(true, Ordering::SeqCst);
    app.exit(0);
}

#[tauri::command]
fn request_app_quit(app: AppHandle) {
    request_quit(&app);
}

fn request_quit(app: &AppHandle) {
    if app.state::<Broker>().busy() {
        show(app);
        let _ = app.emit("quit-request", ());
    } else {
        app.exit(0);
    }
}

// macOS's default Quit item goes directly to NSApplication. Route the menu and
// its keyboard shortcut through the same confirmation path as the status item.
#[cfg(target_os = "macos")]
fn menu(handle: &AppHandle) -> tauri::Result<Menu<tauri::Wry>> {
    let quit = MenuItem::with_id(handle, "app-quit", "退出 AILab3", true, Some("CmdOrCtrl+Q"))?;
    let new = MenuItem::with_id(handle, "app-new", "新建课题…", true, Some("CmdOrCtrl+N"))?;
    let import = MenuItem::with_id(handle, "app-import", "导入课题…", true, Some("CmdOrCtrl+O"))?;
    Menu::with_items(
        handle,
        &[
            &Submenu::with_items(
                handle,
                "AILab3",
                true,
                &[
                    &Native::about(handle, Some("关于 AILab3"), None)?,
                    &Native::separator(handle)?,
                    &Native::services(handle, Some("服务"))?,
                    &Native::separator(handle)?,
                    &Native::hide(handle, Some("隐藏 AILab3"))?,
                    &Native::hide_others(handle, Some("隐藏其他应用"))?,
                    &Native::separator(handle)?,
                    &quit,
                ],
            )?,
            &Submenu::with_items(
                handle,
                "课题",
                true,
                &[
                    &new,
                    &import,
                    &Native::close_window(handle, Some("关闭窗口"))?,
                ],
            )?,
            &Submenu::with_items(
                handle,
                "编辑",
                true,
                &[
                    &Native::undo(handle, Some("撤销"))?,
                    &Native::redo(handle, Some("重做"))?,
                    &Native::separator(handle)?,
                    &Native::cut(handle, Some("剪切"))?,
                    &Native::copy(handle, Some("拷贝"))?,
                    &Native::paste(handle, Some("粘贴"))?,
                    &Native::select_all(handle, Some("全选"))?,
                ],
            )?,
            &Submenu::with_id_and_items(
                handle,
                tauri::menu::WINDOW_SUBMENU_ID,
                "窗口",
                true,
                &[
                    &Native::minimize(handle, Some("最小化"))?,
                    &Native::maximize(handle, Some("缩放"))?,
                    &Native::fullscreen(handle, Some("切换全屏"))?,
                ],
            )?,
        ],
    )
}

fn main() {
    let builder = tauri::Builder::default();
    #[cfg(target_os = "macos")]
    let builder = builder
        .menu(menu)
        .on_menu_event(|app, ev| match ev.id.as_ref() {
            "app-quit" => request_quit(app),
            "app-import" => {
                show(app);
                let _ = app.emit("import-topic", ());
            }
            "app-new" => {
                show(app);
                let _ = app.emit("new-topic", ());
            }
            _ => (),
        });
    let app = builder
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            typography::font_catalog,
            typography::font_settings,
            typography::font_stage,
            typography::font_data,
            typography::font_apply,
            typography::font_discard,
            rpc,
            confirm_quit,
            request_app_quit
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            app.manage(Broker::new(&handle));
            // An isolated workbench must never read the normal profile's font files.
            let root = std::env::var_os("AILAB3_HOME")
                .filter(|p| !p.is_empty())
                .map(std::path::PathBuf::from)
                .filter(|p| p.is_absolute())
                .map(Ok)
                .unwrap_or_else(|| app.path().app_local_data_dir())?;
            app.manage(typography::Fonts::new(&root, false));
            // A desktop session without a notification area must still be usable.
            match install_tray(app) {
                Ok(()) => TRAY.store(true, Ordering::SeqCst),
                Err(e) => eprintln!("System tray unavailable: {e}"),
            }
            Ok(())
        })
        .on_window_event(|window, ev| {
            if let WindowEvent::CloseRequested { api, .. } = ev {
                api.prevent_close();
                if TRAY.load(Ordering::SeqCst) {
                    let _ = window.hide();
                } else {
                    request_quit(window.app_handle());
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("Failed to start AILab3");
    run(app)
}

fn install_tray(app: &tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    let open = MenuItem::with_id(app, "open", "打开工作台", true, None::<&str>)?;
    let new_topic = MenuItem::with_id(app, "new", "新建课题…", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "退出 AILab3", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &new_topic, &quit])?;
    let _tray = TrayIconBuilder::new()
        .icon(
            app.default_window_icon()
                .ok_or("missing tray icon")?
                .clone(),
        )
        .tooltip("AILab3 · 科研工作台")
        .menu(&menu)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => show(app),
            "new" => {
                show(app);
                let _ = app.emit("new-topic", ());
            }
            "quit" => request_quit(app),
            _ => (),
        })
        .build(app)?;
    Ok(())
}

fn run(app: tauri::App) {
    app.run(|handle, event| match event {
        #[cfg(target_os = "macos")]
        RunEvent::Reopen { .. } => show(handle),
        RunEvent::ExitRequested { api, .. } => {
            let broker = handle.state::<Broker>();
            if !EXIT.load(Ordering::SeqCst) && broker.busy() {
                api.prevent_exit();
                show(handle);
                let _ = handle.emit("quit-request", ());
            }
        }
        RunEvent::Exit => handle.state::<Broker>().shutdown(),
        _ => (),
    })
}
