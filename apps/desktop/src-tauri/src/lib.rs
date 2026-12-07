use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_shell::{process::CommandChild, process::CommandEvent, ShellExt};

/// Port + bearer token read from the sidecar's `{"port":...,"token":...}`
/// handshake line (services/api/financeos/main.py).
#[derive(Clone, Serialize, Deserialize)]
pub struct SidecarConnection {
    port: u16,
    token: String,
}

/// The two ways the sidecar process can be running: a `.venv` python
/// invocation in dev builds (fast-iterating on the Python source without a
/// PyInstaller rebuild), or the bundled, PyInstaller-frozen binary resolved
/// through Tauri's sidecar mechanism in release builds (see
/// known-limitations.md).
enum SidecarChild {
    Dev(Child),
    Bundled(CommandChild),
}

impl SidecarChild {
    /// Consumes and kills the child process. Both `Child::kill` and
    /// `CommandChild::kill` take different receivers (`&mut self` vs.
    /// `self`), so this takes `self` by value to cover both uniformly.
    fn kill(self) {
        match self {
            SidecarChild::Dev(mut child) => {
                let _ = child.kill();
            }
            SidecarChild::Bundled(child) => {
                let _ = child.kill();
            }
        }
    }
}

struct SidecarState {
    connection: Mutex<Option<SidecarConnection>>,
    child: Mutex<Option<SidecarChild>>,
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

fn handle_handshake_line(app: &AppHandle, line: &str) {
    match serde_json::from_str::<SidecarConnection>(line) {
        Ok(conn) => {
            log::info!("sidecar handshake complete: port={}", conn.port);
            app.state::<SidecarState>()
                .connection
                .lock()
                .unwrap()
                .replace(conn.clone());
            let _ = app.emit("sidecar-ready", conn);
        }
        Err(e) => {
            log::error!("sidecar handshake line was not valid JSON: {line} ({e})");
        }
    }
}

/// Dev-mode sidecar: spawns `services/api/.venv/bin/python -m financeos.main`
/// directly, so editing the Python source takes effect on the next `tauri
/// dev` restart without rebuilding the PyInstaller binary.
fn spawn_sidecar_dev(app: AppHandle) {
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
        .replace(SidecarChild::Dev(child));

    let app_for_thread = app.clone();
    std::thread::spawn(move || {
        let mut lines = BufReader::new(stdout).lines();
        if let Some(Ok(first_line)) = lines.next() {
            handle_handshake_line(&app_for_thread, &first_line);
        }
        // Keep draining so the child's stdout pipe never fills and blocks it.
        for _ in lines {}
    });
}

/// Release-mode sidecar: resolves and runs the PyInstaller-frozen
/// `financeos-sidecar` binary bundled as a Tauri external binary (see
/// `tauri.conf.json`'s `bundle.externalBin` and the `shell:allow-execute`
/// capability), instead of assuming a `.venv` exists on the machine.
fn spawn_sidecar_bundled(app: AppHandle) {
    let sidecar_command = match app.shell().sidecar("financeos-sidecar") {
        Ok(c) => c,
        Err(e) => {
            log::error!("failed to resolve bundled FinanceOS sidecar binary: {e}");
            return;
        }
    };

    let (mut rx, child) = match sidecar_command.spawn() {
        Ok(pair) => pair,
        Err(e) => {
            log::error!("failed to spawn bundled FinanceOS sidecar: {e}");
            return;
        }
    };

    app.state::<SidecarState>()
        .child
        .lock()
        .unwrap()
        .replace(SidecarChild::Bundled(child));

    let app_for_thread = app.clone();
    tauri::async_runtime::spawn(async move {
        let mut handshake_done = false;
        while let Some(event) = rx.recv().await {
            match event {
                CommandEvent::Stdout(line) => {
                    if !handshake_done {
                        handshake_done = true;
                        handle_handshake_line(&app_for_thread, &String::from_utf8_lossy(&line));
                    }
                }
                CommandEvent::Stderr(line) => {
                    log::warn!("sidecar stderr: {}", String::from_utf8_lossy(&line));
                }
                CommandEvent::Error(e) => {
                    log::error!("sidecar process error: {e}");
                }
                CommandEvent::Terminated(payload) => {
                    log::info!("sidecar process terminated: {payload:?}");
                }
                _ => {}
            }
        }
    });
}

fn spawn_sidecar(app: AppHandle) {
    if cfg!(debug_assertions) {
        spawn_sidecar_dev(app);
    } else {
        spawn_sidecar_bundled(app);
    }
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
        .plugin(tauri_plugin_shell::init())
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
                if let Some(child) = window.state::<SidecarState>().child.lock().unwrap().take() {
                    child.kill();
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running the FinanceOS Tauri application");
}
