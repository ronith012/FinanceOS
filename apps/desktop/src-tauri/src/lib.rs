use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, State};

/// Port + bearer token read from the sidecar's `{"port":...,"token":...}`
/// handshake line (services/api/financeos/main.py).
#[derive(Clone, Serialize, Deserialize)]
pub struct SidecarConnection {
    port: u16,
    token: String,
}

struct SidecarState {
    connection: Mutex<Option<SidecarConnection>>,
    child: Mutex<Option<Child>>,
}

fn repo_root() -> PathBuf {
    // CARGO_MANIFEST_DIR is apps/desktop/src-tauri; the FastAPI sidecar lives
    // at <repo root>/services/api, three levels up.
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .to_path_buf()
}

fn venv_python(api_dir: &PathBuf) -> PathBuf {
    if cfg!(windows) {
        api_dir.join(".venv").join("Scripts").join("python.exe")
    } else {
        api_dir.join(".venv").join("bin").join("python")
    }
}

fn spawn_sidecar(app: AppHandle) {
    let api_dir = repo_root().join("services").join("api");
    let python = venv_python(&api_dir);

    let mut command = Command::new(&python);
    command
        .args(["-m", "financeos.main"])
        .current_dir(&api_dir)
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit());

    let mut child = match command.spawn() {
        Ok(c) => c,
        Err(e) => {
            log::error!("failed to spawn FinanceOS sidecar ({python:?}): {e}");
            return;
        }
    };

    let stdout = child.stdout.take().expect("sidecar stdout not piped");
    app.state::<SidecarState>()
        .child
        .lock()
        .unwrap()
        .replace(child);

    let app_for_thread = app.clone();
    std::thread::spawn(move || {
        let mut lines = BufReader::new(stdout).lines();
        if let Some(Ok(first_line)) = lines.next() {
            match serde_json::from_str::<SidecarConnection>(&first_line) {
                Ok(conn) => {
                    log::info!("sidecar handshake complete: port={}", conn.port);
                    app_for_thread
                        .state::<SidecarState>()
                        .connection
                        .lock()
                        .unwrap()
                        .replace(conn.clone());
                    let _ = app_for_thread.emit("sidecar-ready", conn);
                }
                Err(e) => {
                    log::error!("sidecar handshake line was not valid JSON: {first_line} ({e})");
                }
            }
        }
        // Keep draining so the child's stdout pipe never fills and blocks it.
        for _ in lines {}
    });
}

#[tauri::command]
fn get_connection(state: State<SidecarState>) -> Result<SidecarConnection, String> {
    state
        .connection
        .lock()
        .unwrap()
        .clone()
        .ok_or_else(|| "sidecar not ready yet".to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(SidecarState {
            connection: Mutex::new(None),
            child: Mutex::new(None),
        })
        .invoke_handler(tauri::generate_handler![get_connection])
        .setup(|app| {
            if cfg!(debug_assertions) {
                app.handle().plugin(
                    tauri_plugin_log::Builder::default()
                        .level(log::LevelFilter::Info)
                        .build(),
                )?;
            }
            spawn_sidecar(app.handle().clone());
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                if let Some(mut child) = window.state::<SidecarState>().child.lock().unwrap().take() {
                    let _ = child.kill();
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running the FinanceOS Tauri application");
}
