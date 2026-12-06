# Employee Salary Prediction System

**Employee Salary Prediction System**

This application is a cutting-edge HR tool designed to help organizations predict **Employee Attrition Risk** and determine **Optimal Market Salaries**. Combining machine learning with a premium user interface, it provides actionable insights for talent retention and resource management.

---

## 🚀 Key Features

- **👤 Employee Prediction**: Real-time analysis of individual employees to determine their risk of leaving and their fair market salary based on experience and performance.
- **📊 Team Analysis**: Bulk assessment mode where you can upload a company-wide CSV to generate risk heatmaps and identifying systemic stability issues.
- **🧪 Prediction Simulator**: A "What-If" lab that allows HR managers to simulate how specific changes (e.g., salary boosts or satisfaction improvements) directly impact retention risk.
- **📜 Past Predictions**: Browser-local history (IndexedDB) — private to each visitor, never stored on the server.

---

## 🛠️ Technology Stack

- **Core**: Python 3.14
- **Backend / API**: Flask & Flask-SQLAlchemy
- **Frontend**: Vanilla Javascript, HTML, TailwindCSS (Advanced Glassmorphism UI)
- **Machine Learning**: 
  - `Scikit-learn` (Gradient Boosting Classifier & Regressor)
  - `Joblib` (Model Serialization)
- **Data Engineering**: 
  - `Pandas` & `NumPy` (Preprocessing & Feature Scaling)
- **Visualizations**: 
  - `Chart.js` (Interactive Dashboard & Importance Charts)
- **Database**: 
  - `SQLite` with `flask-sqlalchemy` (Persistent History Logging)
- **Deployment**: 
  - `Vercel` Ready

---

## 🔍 The Machine Learning Approach

The application uses two specialized models trained on historical workforce datasets:

1.  **Attrition Model**: A **Gradient Boosting Classifier** that analyzes factors like satisfaction score, work hours, and tenure to predict the probability of a resignation.
2.  **Salary Model**: A **Gradient Boosting Regressor** that calculates a competitive market salary amount based on the employee's role, experience, and department.
3.  **Interpretability**: The tool provides real-time "Decision Drivers" charts, showing exactly why the AI arrived at a specific result.

---

## 🔐 Public Access & Security

All prediction features are **free and public** — no login, registration, or accounts. Security is enforced at the application level:

- **Anonymous bulk jobs**: uploads are processed ephemerally behind unguessable, expiring `job_token`s (SHA-256-hashed at rest, 30-min TTL). There is no public job listing; other visitors' data cannot be enumerated or accessed.
- **Browser-local history**: prediction and bulk *summaries* persist only in the visitor's IndexedDB (`static/history.js`). Uploaded spreadsheets and per-employee rows are never retained server-side.
- **Upload guards**: 5 MB / 5,000-row / 100-column / 2,000-char-cell limits, magic-byte checks, XLSX zip-bomb protection, concurrency cap (503 when saturated).
- **Abuse protection**: DB-backed per-IP and per-endpoint rate limits (429 + `Retry-After`), global API bucket, admin login lockout.
- **Web hardening**: strict CSP/security headers, explicit CORS origins, `X-Request-ID` tracing, NaN/Infinity and type validation, formula-injection-safe exports.
- **Model integrity**: `models/SHA256SUMS` verifies every artifact before `joblib.load`.

An **admin surface** (`/api/auth`, `/api/org`, `/api/admin`, `/api/audit`) exists separately behind session auth + RBAC for operators only — it is unreachable without credentials. Set `ADMIN_USERNAME`/`ADMIN_PASSWORD` before first run to seed the initial `SUPER_ADMIN`; see `.env.example` for all `ESPS_*` settings.

**Security documentation**: [`docs/security/`](docs/security/) — architecture, findings register, API/upload security, privacy requirements, Cloudflare recommendations, incident response, and test report.

## 📦 Project Structure

- `app.py`: Main Flask application and API endpoints.
- `train.py`: The background script for model training and pipeline building.
- `models/`: Directory containing the serialized AI brains of the project (`attr_model.pkl`, `sal_model.pkl`, encoders, scalers).
- `templates/` & `static/`: Frontend HTML, CSS, and JS files.
- `employee_attrition_data.csv`: Source dataset for analysis.
- `vercel.json`: Configuration for cloud deployment.

---

## 💻 Local Setup & Running

1.  **Clone the Repository**:
    ```bash
    git clone https://github.com/tarun2806/EmployeeSalaryPrediction.git
    cd EmployeeSalaryPrediction
    ```

2.  **Install Dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

3.  **Run the Predictor**:
    ```bash
    python app.py
    ```

---

*Developed with ❤️ as part of the Strategic HR Intelligence Initative.*
