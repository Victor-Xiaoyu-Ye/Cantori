"""Private child of a native desktop window, launched using the bundled interpreter."""
import os
from pathlib import Path
import sys
import threading


def configure_environment():
    # LaunchServices and Explorer don't inherit interactive shell startup files.
    home = Path.home()
    paths = [p for p in os.get_exec_path() if os.path.isabs(p)]
    paths.extend([home / ".local/bin", home / ".opencode/bin", home / ".bun/bin",
                  home / ".volta/bin", home / ".npm-global/bin", home / ".cargo/bin"])
    if os.name == "nt":
        os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
        paths.extend([Path(os.getenv("APPDATA", home / "AppData/Roaming")) / "npm",
                      home / "scoop/shims", home / "AppData/Local/Microsoft/WindowsApps"])
    else:
        paths.extend(["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"])
        versions = home / ".nvm/versions/node"
        try:
            def version(path):
                return tuple(int(n) for n in path.name.lstrip("v").split(".") if n.isdecimal())
            paths.extend(p / "bin" for p in sorted(versions.glob("v*"), key=version, reverse=True))
        except OSError:
            pass
        for name in ("Codex", "ChatGPT"):
            resources = Path("/Applications") / (name + ".app") / "Contents/Resources"
            paths.extend([resources / "codex-cli/CodexCLI.app/Contents/MacOS", resources])
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(str(p) for p in paths if Path(p).is_dir()))
    for key in ("PYTHONHOME", "PYTHONPATH"):
        os.environ.pop(key, None)


def main():
    configure_environment()
    from harness_mux.cli import parser
    from harness_mux.web import Server
    from harness_mux.web.desktop import Desktop

    with Server(parser().parse_args(["--node=local", "web", "--no-open"])) as server:
        server.workspace = Desktop(server.workspace)
        # The window owns our input pipe. Parent exit (including crashes) closes
        # the pipe, so the server never has to listen on a permanent port.
        def supervise():
            try:
                sys.stdin.buffer.read(1)
            finally:
                server.shutdown()

        threading.Thread(target=supervise, name="parent-pipe", daemon=True).start()
        print(f"http://{server.host}/#{server.token}", flush=True)
        server.serve_forever(poll_interval=.2)


if __name__ == "__main__":
    main()
