# Wildlife Population Forecaster

A web application that forecasts wildlife population changes over time using age-structured population models (Leslie matrices). It allows users to compare population projections with and without harvesting and view the results through charts.

## Features
- Population forecasting for three wildlife species.
- Harvest/no-harvest comparison.
- Population trends and age-group distribution visualizations.
- Simulation results stored in SQLite.
- Input validation and automated tests.

## Species Presets
The application includes these example starting populations and model rates:

| Species | Initial population by age group | Fertility rates | Survival rates |
|---|---|---|---|
| Spotted Deer | 120 Fawns, 80 Subadults, 40 Adults | 0.0, 1.4, 0.9 | 0.65, 0.55 |
| Bengal Tiger | 18 Cubs, 14 Juveniles, 12 Subadults, 22 Adults | 0.0, 0.0, 1.1, 2.1 | 0.65, 0.75, 0.85 |
| Asian Elephant | 24 Calves, 32 Juveniles, 56 Prime Adults | 0.0, 0.35, 1.25 | 0.82, 0.88 |

*These are illustrative model inputs for the project, not verified field-survey estimates.*

## Tech Stack
- **Backend:** Python, HTTP API, Leslie matrix calculations
- **Frontend:** React, TypeScript, Vite
- **Database:** SQLite
- **Testing:** pytest, NumPy

## Run the Application Locally

### 1. Install backend dependencies
From the project root:

```bash
python -m pip install numpy pytest
```

### 2. Start the backend
```bash
python api.py
```

### 3. Start the frontend
Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite in your browser.

## Run Tests
From the project root:

```bash
pytest -v
```

The tests check mathematical calculations against NumPy, simulation behaviour, API/database integration, edge cases, and invalid inputs.

## Team Responsibilities
Update this section with your team's names and final task allocation:

- **Mathematical modelling:** Leslie matrix calculations and population simulation.
- **Backend and database:** API endpoints, data handling, and SQLite storage.
- **Frontend and visualisation:** User interface, input controls, and charts.
- **Testing and integration:** Test cases, validation, debugging, and connecting the components.

## Use of AI
AI tools were used as assistance during development for understanding concepts, generating ideas, debugging, and improving code or documentation. Suggestions were reviewed, tested, and checked by the team before being included. The team remains responsible for the implementation and verification of the project.

## Disclaimer
Population forecasts depend on the model assumptions and input rates. Results are educational simulations and should not be treated as official wildlife census data or conservation advice.
