"""จำนวนวันที่มีข้อมูลการจ่ายที่แสดงบนหน้าจอ"""
import data as data_mod
from helpers import plan_row


def test_data_days_is_the_largest_reported_by_sql():
    rows = [plan_row('A', **{'จำนวนวันที่มีข้อมูล': 40}), plan_row('B', **{'จำนวนวันที่มีข้อมูล': 12})]
    assert data_mod.data_days(rows, 90) == 40


def test_data_days_falls_back_to_default_without_rows_or_value():
    assert data_mod.data_days([], 90) == 90
    assert data_mod.data_days([plan_row('A', **{'จำนวนวันที่มีข้อมูล': None})], 90) == 90
