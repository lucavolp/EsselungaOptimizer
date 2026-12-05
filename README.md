# Esselunga Optimizer

Applicazione web PWA mobile-first per ottimizzare il percorso della spesa nei punti vendita **Esselunga di Modena** (**Via Morane** e **Via Canaletto**).

## Funzionalità principali

- **Parsing intelligente della lista**: estrae quantità (`2x`, `x2`, `(2)`, `3 ...`) e tag proprietario (`L`, `T`, `B`, `LT`, `LB`, `TB`, ecc.) mantenendo pesi e volumi (`500g`, `1.5L`, `6x33cl`) nella query di ricerca.
- **Ricerca & Cache SQLite**: interroga `spesaonline.esselunga.it` solo per i prodotti non in cache (TTL 30 giorni) e supporta override manuali permanenti per corsia/reparto.
- **Percorso S-Shape (Serpentina)**: ordina i reparti perimetrali Esselunga (`Ingresso / Ortofrutta` -> `Corsie 1..N` a serpentina alternata -> `Banco Freschi` -> `Surgelati` -> `Casse`) riducendo il backtracking.
- **PWA Mobile-First**: utilizzabile con una mano su smartphone, upload file `.txt`, checkbox persistenti in `localStorage`, badge colorati per proprietario e quantità, shell offline tramite Service Worker.

---

## Installazione e Avvio

### Prerequisiti
- Python **3.11+**

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

Apri il browser su **`http://localhost:8000`** (oppure da smartphone sulla stessa rete Wi-Fi usando l'IP del PC, es. `http://192.168.1.x:8000`).

---

## Test

Esegui l'intera suite di test con:

```bash
pytest -v
```
