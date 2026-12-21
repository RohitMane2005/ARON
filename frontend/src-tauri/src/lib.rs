use std::fs;
use std::io::Cursor;
use std::path::PathBuf;
use std::sync::Mutex;

use base64::Engine as _;
use base64::engine::general_purpose::STANDARD as BASE64;
use image::ImageFormat;
use tauri::{
    AppHandle, Emitter, Manager, WebviewUrl, WebviewWindowBuilder,
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut};

/// Persisted overlay window position (x, y).
struct OverlayPosition(Mutex<Option<(f64, f64)>>);

// ─────────────────────────────────────────────────────────────────
// Tauri Commands
// ─────────────────────────────────────────────────────────────────

/// Read the WebSocket auth token that the Python backend writes at
/// startup to `<home>/.aron/ws_token`.
///
/// This is a NATIVE filesystem read, performed by the trusted Tauri shell —
/// not something a web page in a browser tab can do. That's the point:
/// the backend never serves this token over HTTP/WS, so only this native
/// command (and therefore only this app's own webview, invoking it via
/// `invoke('get_ws_token')`) can ever obtain it. See
/// backend/aron/api/ws_auth.py and frontend/src/lib/wsAuth.ts for the
/// other halves of this mechanism.
#[tauri::command]
fn get_ws_token() -> Result<String, String> {
    let home = std::env::var("USERPROFILE")
        .or_else(|_| std::env::var("HOME"))
        .map_err(|_| "Could not determine home directory".to_string())?;

    let token_path: PathBuf = [home.as_str(), ".aron", "ws_token"].iter().collect();

    fs::read_to_string(&token_path)
        .map(|s| s.trim().to_string())
        .map_err(|e| format!("Could not read token file at {:?}: {e}", token_path))
}

/// Capture the primary monitor's screen content, encode as JPEG, return
/// base64. The overlay window is briefly hidden so it does not appear in
/// the capture.
#[tauri::command]
async fn capture_screen(app: AppHandle) -> Result<String, String> {
    // Briefly hide overlay so it doesn't appear in the screenshot
    if let Some(overlay) = app.get_webview_window("overlay") {
        let _ = overlay.hide();
        // Short delay to let the compositor remove the window
        tokio::time::sleep(std::time::Duration::from_millis(150)).await;
    }

    let result = tokio::task::spawn_blocking(|| {
        let monitors = xcap::Monitor::all().map_err(|e| format!("Monitor enumeration failed: {e}"))?;
        let primary = monitors
            .into_iter()
            .find(|m| m.is_primary())
            .or_else(|| xcap::Monitor::all().ok().and_then(|m| m.into_iter().next()))
            .ok_or_else(|| "No monitor found".to_string())?;

        let img = primary.capture_image().map_err(|e| format!("Screen capture failed: {e}"))?;

        // Encode as JPEG (quality ~80) to stay within Groq's 4MB base64 limit
        let mut buf = Cursor::new(Vec::new());
        let rgba = image::DynamicImage::ImageRgba8(img);
        rgba.write_to(&mut buf, ImageFormat::Jpeg)
            .map_err(|e| format!("JPEG encoding failed: {e}"))?;

        let b64 = BASE64.encode(buf.into_inner());
        Ok::<String, String>(b64)
    })
    .await
    .map_err(|e| format!("Capture task panicked: {e}"))?;

    // Re-show overlay
    if let Some(overlay) = app.get_webview_window("overlay") {
        let _ = overlay.show();
        let _ = overlay.set_focus();
    }

    result
}

/// Create (if needed) and show/hide the overlay window.
#[tauri::command]
async fn toggle_overlay(app: AppHandle) -> Result<(), String> {
    if let Some(overlay) = app.get_webview_window("overlay") {
        // Already exists — toggle visibility
        let visible = overlay.is_visible().unwrap_or(false);
        if visible {
            // Save position before hiding
            if let Ok(pos) = overlay.outer_position() {
                if let Some(state) = app.try_state::<OverlayPosition>() {
                    *state.0.lock().unwrap() = Some((pos.x as f64, pos.y as f64));
                }
            }
            overlay.hide().map_err(|e| e.to_string())?;
        } else {
            overlay.show().map_err(|e| e.to_string())?;
            overlay.set_focus().map_err(|e| e.to_string())?;
        }
    } else {
        // Create the overlay window
        let url = WebviewUrl::App("overlay.html".into());
        let builder = WebviewWindowBuilder::new(&app, "overlay", url)
            .title("Aron Overlay")
            .inner_size(420.0, 640.0)
            .decorations(false)
            .always_on_top(true)
            .transparent(true)
            .content_protected(true)
            .skip_taskbar(true)
            .resizable(true)
            .visible(true);

        let window = builder.build().map_err(|e| e.to_string())?;

        // Restore saved position if available
        if let Some(state) = app.try_state::<OverlayPosition>() {
            if let Some((x, y)) = *state.0.lock().unwrap() {
                let _ = window.set_position(tauri::PhysicalPosition::new(x as i32, y as i32));
            }
        }

        let _ = window.set_focus();
    }
    Ok(())
}

/// Toggle content-protection (exclude from screen recording) on the
/// overlay window.
#[tauri::command]
async fn set_capture_protection(app: AppHandle, enabled: bool) -> Result<(), String> {
    if let Some(overlay) = app.get_webview_window("overlay") {
        overlay
            .set_content_protected(enabled)
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

// ─────────────────────────────────────────────────────────────────
// App entry
// ─────────────────────────────────────────────────────────────────

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(OverlayPosition(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![
            get_ws_token,
            capture_screen,
            toggle_overlay,
            set_capture_protection,
        ])
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_positioner::init())
        .setup(|app| {
            // ── Logging (debug only) ────────────────────────────────
            if cfg!(debug_assertions) {
                app.handle().plugin(
                    tauri_plugin_log::Builder::default()
                        .level(log::LevelFilter::Info)
                        .build(),
                )?;
            }

            // ── System Tray ─────────────────────────────────────────
            let _tray = TrayIconBuilder::new()
                .tooltip("Aron — AI Desktop Copilot")
                .icon(app.default_window_icon().cloned().unwrap())
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        let app = tray.app_handle().clone();
                        tauri::async_runtime::spawn(async move {
                            let _ = toggle_overlay(app).await;
                        });
                    }
                })
                .build(app)?;

            // ── Global Shortcut: Ctrl+Shift+S → capture screen ──────
            let shortcut = Shortcut::new(
                Some(Modifiers::CONTROL | Modifiers::SHIFT),
                Code::KeyS,
            );

            let handle = app.handle().clone();
            app.global_shortcut().on_shortcut(shortcut, move |_app, _shortcut, event| {
                if event.state == tauri_plugin_global_shortcut::ShortcutState::Pressed {
                    let h = handle.clone();
                    tauri::async_runtime::spawn(async move {
                        // Ensure overlay is visible first
                        if h.get_webview_window("overlay").is_none() {
                            let _ = toggle_overlay(h.clone()).await;
                        } else if let Some(ov) = h.get_webview_window("overlay") {
                            if !ov.is_visible().unwrap_or(false) {
                                let _ = ov.show();
                                let _ = ov.set_focus();
                            }
                        }

                        // Capture and emit to overlay
                        match capture_screen(h.clone()).await {
                            Ok(b64) => {
                                let _ = h.emit_to("overlay", "screen-captured", b64);
                            }
                            Err(err) => {
                                let _ = h.emit_to("overlay", "capture-error", err);
                            }
                        }
                    });
                }
            })?;

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
