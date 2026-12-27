#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod service;
use serde_json::{json, Value};
use service::Service;
use std::{thread, time::Duration};
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Emitter, Manager, WindowEvent,
};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_notification::NotificationExt;

fn permitted(op: &str) -> bool {
    matches!(
        op,
        "snapshot"
            | "rooms"
            | "choices"
            | "confirm"
            | "refresh"
            | "history"
            | "trend"
            | "settings"
            | "bind"
            | "unbind"
            | "network"
            | "diagnose"
            | "retry"
            | "card"
            | "check_update"
            | "install_update"
    )
}

#[tauri::command]
async fn campus(app: AppHandle, op: String, args: Value) -> Result<Value, String> {
    if !permitted(&op) || args.to_string().len() > 65536 || !args.is_object() {
        return Err("无效的操作请求".into());
    }
    let exit_after_update = op == "install_update";
    let host = app.clone();
    let result = tauri::async_runtime::spawn_blocking(move || host.state::<Service>().call(&op, args))
        .await
        .map_err(|_| "本地服务异常，请重试。".to_string())??;
    if exit_after_update && result == true {
        app.exit(0);
    }
    Ok(result)
}

#[tauri::command]
fn startup(app: AppHandle, enabled: Option<bool>) -> Result<bool, String> {
    let manager = app.autolaunch();
    if let Some(value) = enabled {
        if value {
            manager.enable()
        } else {
            manager.disable()
        }
        .map_err(|_| "无法修改开机自启设置")?;
    }
    manager
        .is_enabled()
        .map_err(|_| "无法获取开机自启状态".into())
}

fn show(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn monitor(app: AppHandle) {
    let service = app.state::<Service>();
    let mut last = Value::Null;
    loop {
        match service.call("tick", json!({})) {
            Ok(status) => {
                let snapshot = &status["snapshot"];
                if snapshot != &last {
                    let _ = app.emit("campus-change", snapshot);
                    last = snapshot.clone();
                }
                if let Some(notices) = status["notices"].as_object() {
                    let mut delivered = json!({});
                    for (name, text) in notices {
                        if let Some(body) = text.as_str() {
                            let body = if name == "auth" {
                                "登录已过期，请打开广财校园工具箱重新登录。"
                            } else {
                                body
                            };
                            if app
                                .notification()
                                .builder()
                                .title("广财校园工具箱")
                                .body(body)
                                .show()
                                .is_ok()
                            {
                                delivered[name] = text.clone();
                            }
                        }
                    }
                    if delivered != json!({}) {
                        let _ = service.call("ack", delivered);
                    }
                }
            }
            Err(message) => {
                last = Value::Null;
                let _ = app.emit("campus-error", message);
            }
        }
        thread::sleep(Duration::from_secs(30));
    }
}

fn main() {
    if std::env::args().any(|arg| arg == "--self-check") {
        std::process::exit(if service::self_check().is_ok() { 0 } else { 1 });
    }
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show(app)))
        .plugin(tauri_plugin_notification::init())
        .plugin(
            tauri_plugin_autostart::Builder::new()
                .app_name(if cfg!(debug_assertions) {
                    "GDUFE Toolbox Dev"
                } else {
                    "GDUFE Campus Balance"
                })
                .arg("--startup")
                .build(),
        )
        .invoke_handler(tauri::generate_handler![campus, startup])
        .setup(|app| {
            let profile = if cfg!(debug_assertions) {
                Some(app.path().app_local_data_dir()?.join("dev-profile"))
            } else {
                None
            };
            app.manage(Service::new(profile));
            let open = MenuItem::with_id(app, "open", "打开广财校园工具箱", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "退出并停止监控", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &quit])?;
            TrayIconBuilder::new()
                .icon(app.default_window_icon().expect("bundled icon").clone())
                .tooltip("广财校园工具箱")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "open" => show(app),
                    "quit" => app.exit(0),
                    _ => (),
                })
                .on_tray_icon_event(|tray, event| {
                    if matches!(
                        event,
                        TrayIconEvent::Click {
                            button: MouseButton::Left,
                            button_state: MouseButtonState::Up,
                            ..
                        }
                    ) {
                        show(tray.app_handle());
                    }
                })
                .build(app)?;
            if !std::env::args().any(|arg| arg == "--startup") {
                show(app.handle());
            }
            let handle = app.handle().clone();
            thread::spawn(move || monitor(handle));
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.hide().is_ok() {
                    api.prevent_close();
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("failed to launch desktop app");
}

#[cfg(test)]
mod tests {
    #[test]
    fn ui_cannot_acknowledge_or_schedule_notices() {
        for op in ["ack", "tick", "../service", "exec", "read", ""] {
            assert!(!super::permitted(op));
        }
        assert!(super::permitted("history"));
    }
}
