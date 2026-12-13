"""Pemilihan kanal & satuan RPM / torque (temuan 13 Des: KIRA 003, KB 579, LIBO SE 91, AMPUH 0036, BEKA 00257)."""
import numpy as np
import pandas as pd
import pytest

from app.ingest.rotary import fix_rotary

N = 3 * 3600 // 10          # 3 jam, 10 detik


def frame(rpm, torque, adv=600.0, n=N):
    return pd.DataFrame({"ts": pd.date_range("2026-08-01", periods=n, freq="10s", tz="UTC"), "flow_in": 500.0,
                         "hole_depth": np.linspace(1000, 1000 + adv, n), "rpm": rpm, "torque": torque}, index=range(n))


def test_other_channel_used_when_main_is_dead():
    df = frame(0.0, 0.0)
    m = {"rpm": "RPM", "torque": "TORQUE"}
    notes = fix_rotary(df, {"rpm": {"RPM": df["rpm"], "SURFRPM": pd.Series(60.0, df.index)},
                            "torque": {"TORQUE": df["torque"], "TORQUE__1": pd.Series(7.5, df.index)}}, m)
    assert df["rpm"].eq(60).all() and df["torque"].eq(7.5).all()
    assert m == {"rpm": "SURFRPM", "torque": "TORQUE__1"} and len(notes) == 2


def test_dead_everywhere_becomes_empty_only_with_drilling_evidence():
    df = frame(0.0, 0.19)
    fix_rotary(df, {}, {"rpm": "RPM", "torque": "TORQUE"})
    assert df["rpm"].isna().all() and df["torque"].isna().all()
    short = frame(0.0, 0.0, adv=20.0)                       # slide pendek / sirkulasi: 0 memang 0
    assert fix_rotary(short, {}, {"rpm": "RPM"}) == [] and short["rpm"].eq(0).all()


def test_healthy_channel_untouched():
    df = frame(np.where(np.arange(N) % 2, 60.0, 0.0), 8.0)
    before = df.copy()
    assert fix_rotary(df, {"rpm": {"TDRPM": pd.Series(99.0, df.index)}}, {"rpm": "RPM", "torque": "TORQUE"}) == []
    pd.testing.assert_frame_equal(df, before)


def test_ftlb_converted_per_block():
    """Satuan berganti di tengah file; baris diam di blok ft·lb (40 ft·lb) ikut dibagi, blok kft·lb tidak."""
    i = np.arange(N)
    rpm = np.where(i % 4 == 0, 0.0, 60.0)
    tq = np.where(i < N // 3, np.where(rpm > 0, 6500.0, 40.0), np.where(rpm > 0, 8.0, 0.1))
    df = frame(rpm, tq)
    notes = fix_rotary(df, {}, {"rpm": "RPM", "torque": "TORQUE"})
    a, b = df.iloc[: N // 3], df.iloc[N // 3:]
    assert a["torque"].max() == pytest.approx(6.5) and a["torque"].min() == pytest.approx(0.04)
    assert b["torque"].max() == 8.0 and b["torque"].min() == pytest.approx(0.1)
    assert notes[0][1] == "Torque berisi ft·lb"


def test_impossible_torque_spike_dropped():
    tq = np.full(N, 8.0); tq[100], tq[200] = 270383.0, 4424.0        # salah baca sensor · satu baris ft·lb
    df = frame(60.0, tq)
    fix_rotary(df, {}, {"rpm": "RPM", "torque": "TORQUE"})
    assert np.isnan(df["torque"][100]) and df["torque"][200] == pytest.approx(4.424) and df["torque"][300] == 8.0
