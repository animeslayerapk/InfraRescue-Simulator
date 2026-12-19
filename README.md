# InfraRescue — Infrastructure Incident Lab

A scenario-driven infrastructure troubleshooting and incident-response simulator built with Streamlit.

## Original Website Reference

**Original reference website:** [SysAdmin Simulator](https://sys-admin-simulator.com/)

The reference website describes itself as a browser-based system-administration and incident-response sandbox, including simulated infrastructure outages, DNS failures, topology visualization, and incident diagnosis. These concepts informed the educational direction of InfraRescue.

**Important clarification:** InfraRescue is an independent educational implementation inspired by selected incident-response and troubleshooting concepts. It is not the official SysAdmin Simulator website and is not an exact reproduction of all its features. It does not copy third-party source code or access real infrastructure.

## Interactive mechanics

- Four incidents: database connection-pool exhaustion, stale DNS record, full log partition, and runaway CPU worker.
- Live topology diagram with service-health states.
- Simulated diagnostic terminal supporting help, status, topology, logs api, check db, check dns, check disk, and check cpu.
- Evidence-based remediation choices. Correct fixes update the simulated state; ineffective fixes are recorded and reduce the response score.
- Incident timeline, root-cause reveal after resolution, and downloadable JSON/CSV reports.
- Scenario switching and reset controls.

## Live Demo

https://infrarescue-simulator.streamlit.app/

## Run locally

1. Install Python 3.10+.
2. Create a virtual environment: `python -m venv .venv`
3. Install dependencies: `pip install -r requirements.txt`
4. Start the app: `streamlit run app.py`

## Deploy

Create a Streamlit Community Cloud app from this public repository and set the main file path to `app.py`.

## Scope and safety

This is a training simulator. Terminal commands return scenario-defined simulated output; the app does not connect to, scan, or modify real servers. Metrics are illustrative scenario states, not live telemetry. The implementation reproduces selected learning mechanics; it is not a full reproduction of the reference platform's Chaos Engine, real command execution, Ansible/Terraform tools, or account/leaderboard systems.

## Demo flow

1. Open the API outage scenario and inspect the topology.
2. Run status, logs api, and check db.
3. Try an ineffective remediation to show feedback and score penalty.
4. Apply the database-pool remediation.
5. Run status again and show the recovered state.
6. Open the timeline and download the JSON report.
7. Switch to DNS failure and investigate using check dns.

Student: Saad | Roll number: MSDS26018
