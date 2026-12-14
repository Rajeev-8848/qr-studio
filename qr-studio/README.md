# QR Studio

A minimal QR code generator built with Flask, HTML, CSS and vanilla JavaScript.

## Run locally

```bash
cd qr-studio
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

## Structure

```
qr-studio/
├── app.py              Flask server and API
├── requirements.txt
├── templates/index.html
├── static/css/style.css
├── static/js/app.js
└── generated/          created automatically (saved QR images + history.json)
```
