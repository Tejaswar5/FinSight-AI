# Testing Guide

Run backend tests with `cd backend; python -m pytest -q`. The current suite covers core financial totals/variance/answer behavior and API health. Add endpoint tests for upload validation, forecasts, scenarios, anomaly boundaries and report contents before release. Add test database fixtures for repository integration once persistence is connected. Frontend has a production build script; automated component and Playwright suites are not yet configured.
