# Logic Labs

A browser-based digital logic circuit editor and simulator built with **HTML, CSS, JavaScript, Python, Flask, and NumPy**.

Logic Labs lets you build digital circuits in a visual editor, simulate their behaviour, inspect truth tables, and explore reusable combinational and sequential circuit blocks.

## Features

- **Visual circuit editor** for placing logic components and connecting them with wires.
- **Logic gates:** AND, OR, NOT, NAND, NOR, XOR, and XNOR.
- **Interactive simulation:** change input values and observe signal propagation.
- **Truth table generation** for a circuit.
- **Pre-designed circuit blocks**, including:
  - Adders: Half Adder, Full Adder, 4-bit Adder
  - Multiplexers: 2:1, 4:1, and 8:1
  - Demultiplexers: 1:2 and 1:4
  - Encoders: 4:2 and 8:3
  - Decoders: 2:4 and 3:8
  - Latches: SR Latch and D Latch
  - Flip-flops: D, JK, T, and SR
- **Sequential circuit support**, including state-holding feedback circuits.
- **Clock controls** for experimenting with clock-driven circuits.
- **Waveform/timing view** for observing signal changes over time.
- **Editing tools** such as undo, redo, zoom, fit view, and circuit clearing.
- **Circuit save/load** using the editor's file controls.

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, Flask |
| Simulation | NumPy |
| API communication | HTTP / JSON |

## Project Structure

```text
logic-lab/
├── static/
│   ├── index.html
│   ├── logo.png
│   └── favicon.png
├── server.py
├── engine.py
├── chips.py
├── bench.py
├── test_chips.py
├── test_fixes.py
├── requirements.txt
├── .gitignore
└── README.md
```

> Keep the `static/` directory and its assets in place. Flask serves the application interface from `static/index.html`.

## Requirements

- Python 3.10 or newer recommended
- pip
- A modern web browser

## Run Locally

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/logic-lab.git
cd logic-lab
```

Replace `YOUR_USERNAME` with your GitHub username.

### 2. Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Windows (Command Prompt):**

```bat
python -m venv .venv
.venv\Scripts\activate
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

For deployment with Gunicorn, make sure `gunicorn` is included in `requirements.txt`:

```text
flask>=3.0
numpy>=1.24
gunicorn
```

### 4. Start the application

```bash
python server.py
```

Open the local address in your browser:

```text
http://127.0.0.1:5000
```

## API Endpoints

The Flask backend exposes these endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/` | Serves the Logic Labs web interface |
| `GET` | `/api/chips` | Returns the available predefined chip catalog |
| `POST` | `/api/compile` | Compiles a circuit and returns signal values and simulation statistics |
| `POST` | `/api/set` | Applies input changes to the compiled circuit and returns changed signals |
| `POST` | `/api/truth` | Generates a truth table for the submitted circuit |

### Example: Get the chip catalog

```bash
curl http://127.0.0.1:5000/api/chips
```

The POST endpoints accept JSON request bodies. The circuit endpoints use `components` and `wires`; `/api/set` also uses a `changes` object. The live simulation endpoints use `session` and `doc` identifiers to keep a circuit state associated with a browser tab/document.

## Deploy on Render

This project can be deployed as a **Render Web Service**.

1. Push the project to a GitHub repository.
2. In the Render dashboard, choose **New → Web Service**.
3. Connect the GitHub repository.
4. Use the following settings:

| Setting | Value |
|---|---|
| Runtime / Language | Python |
| Root Directory | Leave blank if `server.py` is in the repository root |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn server:app` |

5. Ensure `gunicorn` is listed in `requirements.txt`.
6. Deploy the service and open the URL provided by Render.

Render provides a `PORT` environment variable. Gunicorn binds to the service port automatically when run with:

```bash
gunicorn server:app --bind 0.0.0.0:$PORT
```

Use that command as the Render start command if you want to specify the bind address and port explicitly.

### Notes about free hosting

- Free hosting plans can have usage limits and may spin down after inactivity. The first request after a spin-down can take longer.
- The current backend stores live simulation sessions in process memory. Those sessions are temporary and can be lost when the service restarts or the instance is replaced.
- The backend has a bounded in-memory session cache. This is not persistent user storage or a substitute for a database.
- For a public multi-user deployment, review session isolation, resource limits, and error handling before relying on it for important work.

## Tests and Benchmark

The repository includes test and benchmark scripts:

```bash
python test_chips.py
python test_fixes.py
python bench.py
```

`bench.py` runs correctness checks and performance benchmarks. The benchmark can take time and should be run locally rather than as part of the web-service startup command.

## Development Notes

- `engine.py` contains the circuit simulation engine.
- `chips.py` defines reusable circuit blocks and expands them into gate-level components before simulation.
- `server.py` provides the Flask routes and serves the frontend.
- `static/index.html` contains the browser-based application.

## Contributing

Contributions and suggestions are welcome.

1. Fork the repository.
2. Create a feature branch.
3. Make and test your changes.
4. Submit a pull request describing the change.

## License

No license is currently specified. Unless a license is added to this repository, the project should be treated as **all rights reserved** by its copyright holder.
