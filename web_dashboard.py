import json
import time
import numpy as np
import streamlit as st
from pathlib import Path

STATE_FILE = Path("shared_state.json")

st.set_page_config(layout="wide")
st.title("⚡ Crypto HFT Trading Dashboard")

placeholder = st.empty()

def read_state():
    if not STATE_FILE.exists():
        return None
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except json.JSONDecodeError:
        return None


while True:
    state = read_state()
    if state is None:
        st.warning("Waiting for trading engine...")
        time.sleep(1)
        continue

    pnl = state["pnl"]
    latency = state["latency"]
    spread = state["spread"]
    vol = state["vol"]

    with placeholder.container():
        k1, k2, k3, k4 = st.columns(4)

        k1.metric("PnL", f"{pnl[-1]:.2f}" if pnl else "0.00")
        k2.metric("Position", state["position"])
        k3.metric("Cash", f"{state['cash']:.2f}")
        k4.metric("Avg Latency (ns)", f"{np.mean(latency):.1f}" if latency else "0")

        st.subheader("PnL Curve")
        st.line_chart(pnl)

        st.subheader("Latency Distribution")
        if latency:
            st.bar_chart(np.histogram(latency, bins=30)[0])

        st.subheader("Spread vs Volatility")
        if spread and vol:
            st.scatter_chart({"volatility": vol, "spread": spread})

    time.sleep(1)
    st.rerun()
