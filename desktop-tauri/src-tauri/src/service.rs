use serde_json::{json, Value};
use std::{
    io::{BufRead, BufReader, Write},
    path::{Path, PathBuf},
    process::{Child, ChildStdin, ChildStdout, Command, Stdio},
    sync::Mutex,
};

const OFFLINE: &str = "本地服务不可用。请确认解压了完整的程序目录，然后重试。";

struct Session {
    process: Child,
    writer: ChildStdin,
    reader: BufReader<ChildStdout>,
}

impl Session {
    fn open(data_dir: Option<&Path>) -> Result<Self, String> {
        let root = std::env::current_exe().map_err(|_| OFFLINE)?;
        let program = root
            .parent()
            .ok_or(OFFLINE)?
            .join("campus-service/campus-service.exe");
        let mut cmd = if program.is_file() {
            Command::new(program)
        } else if cfg!(debug_assertions) {
            let project = Path::new(env!("CARGO_MANIFEST_DIR"))
                .parent()
                .ok_or(OFFLINE)?;
            let mut py = Command::new(project.join("../.venv-windows/Scripts/python.exe"));
            py.arg("-B").arg(project.join("bridge/service.py"));
            py
        } else {
            return Err(OFFLINE.into());
        };
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        if let Some(dir) = data_dir {
            cmd.arg(dir);
        } else {
            cmd.arg("--desktop").arg(std::process::id().to_string());
        }
        let mut child = cmd
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| OFFLINE)?;
        Ok(Self {
            writer: child.stdin.take().ok_or(OFFLINE)?,
            reader: BufReader::new(child.stdout.take().ok_or(OFFLINE)?),
            process: child,
        })
    }
    fn exchange(&mut self, op: &str, args: Value) -> std::io::Result<Value> {
        let body = serde_json::to_vec(&json!({"op":op, "args":args}))?;
        self.writer.write_all(&body)?;
        self.writer.write_all(b"\n")?;
        self.writer.flush()?;
        let mut reply = String::new();
        self.reader.read_line(&mut reply)?;
        Ok(serde_json::from_str(&reply)?)
    }
}

impl Drop for Session {
    fn drop(&mut self) {
        let _ = self.process.kill();
        let _ = self.process.wait();
    }
}

pub struct Service {
    dir: Option<PathBuf>,
    session: Mutex<Option<Session>>,
}

impl Service {
    pub fn new(dir: Option<PathBuf>) -> Self {
        Self {
            dir,
            session: Mutex::new(None),
        }
    }
    pub fn call(&self, op: &str, args: Value) -> Result<Value, String> {
        let mut guard = self.session.lock().map_err(|_| OFFLINE)?;
        if guard.is_none() {
            *guard = Some(Session::open(self.dir.as_deref())?);
        }
        let result = guard.as_mut().ok_or(OFFLINE)?.exchange(op, args);
        match result {
            Ok(reply) if reply["ok"] == true => Ok(reply["data"].clone()),
            Ok(reply) => Err(reply["error"].as_str().unwrap_or(OFFLINE).to_owned()),
            Err(_) => {
                // Reconnect on the next command. Never replay a possibly completed write.
                *guard = None;
                Err(OFFLINE.into())
            }
        }
    }
}

// Exercise the packaged service without initializing a window, tray or actual user profile.
pub fn self_check() -> Result<(), String> {
    let dir = std::env::temp_dir().join(format!(
        "gdufe-check-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir(&dir).map_err(|_| OFFLINE)?;
    let service = Service::new(Some(dir.clone()));
    let result = (|| {
        let snapshot = service.call("snapshot", json!({}))?;
        let history = service.call(
            "history",
            json!({"start":"2026-01-01","end":"2026-01-02","page":0}),
        )?;
        let tick = service.call("tick", json!({}))?;
        if snapshot["connected"] != false || tick["snapshot"] != snapshot || history["total"] != 0 {
            return Err("Invalid isolated profile".into());
        }
        Ok(())
    })();
    drop(service);
    let _ = std::fs::remove_dir_all(dir);
    result
}
