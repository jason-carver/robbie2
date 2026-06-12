# AGENTS.md

## Cursor Cloud specific instructions

### What this project is
`picar-x` is a **Raspberry Pi hardware control library** (the `picarx` Python
package) for the SunFounder PiCar-X robot car. It is **not** a web app or
service: there is no server, database, or HTTP endpoint, and there is **no
automated test suite** in the repo. The `example/` and `gpt_examples/` folders
are runnable scripts intended for a physical Pi + Robot HAT board.

### Dependencies (handled by the update script)
- The package itself declares no deps (`pyproject.toml` `dependencies = []`).
- Its real runtime dependency is **`robot_hat`**, which must come from the
  GitHub **`2.5.x`** branch (`git+https://github.com/sunfounder/robot-hat.git@2.5.x`).
  Do **not** use the PyPI `robot_hat` (currently 2.3.0) — it is an incompatible
  API rewrite and is missing `ADC`, `PWM`, `fileDB`, `Grayscale_Module`, so
  `import picarx` will fail with it.
- `robot_hat` 2.5.x in turn needs `lgpio` and `pyaudio` (the latter builds
  against the `portaudio19-dev` + `python3-dev` system packages, already present
  in the VM snapshot). pip installs go to `~/.local` (`--user`).

### Hardware limitation on the cloud VM (important)
The VM is x86 and has no Pi hardware, so the hardware path cannot run:
- `robot_hat` reads `/proc/device-tree/` at import, opens an `lgpio` gpiochip,
  and talks over I2C — none exist here, so a bare `import picarx` /
  `Picarx()` will raise.
- To exercise the **pure-Python control logic** (steering kinematics,
  motor-speed mapping, sensor read wrappers) without hardware, inject a fake
  `robot_hat` module into `sys.modules` providing `Pin, PWM, Servo, ADC, fileDB,
  Grayscale_Module, Ultrasonic, utils` before importing `picarx`. See the
  approach captured in the setup PR's `picarx_hello_world.log` artifact.
- `picarx.py` calls `os.getlogin()`, which raises in a headless (no controlling
  TTY) shell. Patch it (`os.getlogin = lambda: getpass.getuser()`) or run under
  a pseudo-TTY (`script -qec '...' /dev/null`).

### Common commands
- Install (editable): `pip install -e .`
- Build wheel/sdist: `python -m build`
- Lint proxy (no linter configured): `python -m py_compile picarx/*.py example/*.py gpt_examples/*.py`
- Tests: none exist.

### Examples
Most scripts in `example/` and `gpt_examples/` require the physical robot and/or
external services (OpenAI/Doubao APIs, Ollama, camera via `vilib`/`picamera2`,
offline STT/TTS engines). They cannot run end-to-end in this VM.
