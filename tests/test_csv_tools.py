import unittest

from mistralai import agents

from main import describe_columns, filter_rows, group_aggregate, load_csv
from main import Aggregation, FilterCondition


CSV_COMMA = """name,department,salary,join_date,active
Anna,Krotki,"1 234,56",2024-01-15,tak
Piotr,Krotki,"2 000,00",2023-06-01,nie
Zona,IT,"3 500,50",2024-11-20,tak
Marek,IT,,2022-03-10,tak
"""

CSV_SEMICOLON = """produkt;kategoria;cena
Chleb;pieczywo;4,50
Masło;nabiał;8,99
Bułka;pieczywo;1,25
"""


class LoadCsvTest(unittest.TestCase):
    def test_comma_delimiter(self):
        result = load_csv(CSV_COMMA)
        self.assertEqual(result["delimiter"], ",")
        self.assertEqual(result["rows"], 4)
        self.assertEqual(result["columns"], ["name", "department", "salary", "join_date", "active"])

    def test_semicolon_delimiter(self):
        result = load_csv(CSV_SEMICOLON)
        self.assertEqual(result["delimiter"], ";")
        self.assertEqual(result["rows"], 3)

    def test_empty_content_fails(self):
        with self.assertRaises(agents.ToolError):
            load_csv("   ")

    def test_duplicate_and_empty_headers(self):
        result = load_csv("a,a,,b\n1,2,3,4\n")
        self.assertEqual(result["columns"], ["a", "a_2", "column_3", "b"])


class DescribeColumnsTest(unittest.TestCase):
    def test_types_and_stats(self):
        result = {entry["column"]: entry for entry in describe_columns(CSV_COMMA)}
        self.assertEqual(result["salary"]["type"], "number")
        self.assertEqual(result["salary"]["min"], 1234.56)
        self.assertEqual(result["salary"]["max"], 3500.5)
        self.assertEqual(result["salary"]["empty"], 1)
        self.assertEqual(result["join_date"]["type"], "date")
        self.assertEqual(result["active"]["type"], "bool")
        self.assertEqual(result["name"]["type"], "text")
        self.assertEqual(result["name"]["distinct"], 4)


class FilterRowsTest(unittest.TestCase):
    def test_numeric_comparison_with_spaces(self):
        result = filter_rows(CSV_COMMA, [FilterCondition(column="salary", op="gt", value="2000")])
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["rows"][0]["name"], "Zona")
        result = filter_rows(CSV_COMMA, [FilterCondition(column="salary", op="gte", value="2000")])
        self.assertEqual(result["total"], 2)

    def test_text_contains_case_insensitive(self):
        result = filter_rows(CSV_COMMA, [FilterCondition(column="department", op="contains", value="it")])
        self.assertEqual(result["total"], 2)

    def test_in_operator(self):
        result = filter_rows(CSV_COMMA, [FilterCondition(column="department", op="in", value="IT,Krotki")])
        self.assertEqual(result["total"], 4)
        result = filter_rows(CSV_COMMA, [FilterCondition(column="department", op="in", value="IT, Krotki")])
        self.assertEqual(result["total"], 4)
        result = filter_rows(CSV_COMMA, [FilterCondition(column="department", op="in", value="IT,HR")])
        self.assertEqual(result["total"], 2)

    def test_numeric_equality_across_formats(self):
        result = filter_rows(CSV_COMMA, [FilterCondition(column="salary", op="eq", value="2000,00")])
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["rows"][0]["name"], "Piotr")

    def test_unknown_column_fails(self):
        with self.assertRaises(agents.ToolError):
            filter_rows(CSV_COMMA, [FilterCondition(column="missing", op="eq", value="x")])

    def test_limit_caps_rows_but_not_total(self):
        result = filter_rows(CSV_COMMA, [FilterCondition(column="active", op="eq", value="tak")], limit=2)
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["returned"], 2)
        self.assertEqual(len(result["rows"]), 2)


class GroupAggregateTest(unittest.TestCase):
    def test_grouped_aggregates(self):
        result = group_aggregate(
            CSV_COMMA,
            group_by=["department"],
            aggregations=[
                Aggregation(column="", func="count"),
                Aggregation(column="salary", func="sum"),
                Aggregation(column="salary", func="avg"),
                Aggregation(column="salary", func="max"),
            ],
        )
        self.assertEqual(result["group_count"], 2)
        groups = {g["group"]["department"]: g["aggregates"] for g in result["groups"]}
        self.assertEqual(groups["Krotki"]["count"], 2)
        self.assertEqual(groups["Krotki"]["sum(salary)"], 3234.56)
        self.assertEqual(groups["Krotki"]["avg(salary)"], 1617.28)
        self.assertEqual(groups["IT"]["count"], 2)
        self.assertEqual(groups["IT"]["sum(salary)"], 3500.5)
        self.assertEqual(groups["IT"]["max(salary)"], 3500.5)

    def test_non_numeric_values_ignored(self):
        result = group_aggregate(
            CSV_SEMICOLON,
            group_by=["kategoria"],
            aggregations=[Aggregation(column="cena", func="min")],
        )
        groups = {g["group"]["kategoria"]: g["aggregates"] for g in result["groups"]}
        self.assertEqual(groups["pieczywo"]["min(cena)"], 1.25)

    def test_unknown_group_column_fails(self):
        with self.assertRaises(agents.ToolError):
            group_aggregate(CSV_COMMA, group_by=["missing"], aggregations=[Aggregation(column="", func="count")])

    def test_no_aggregations_fails(self):
        with self.assertRaises(agents.ToolError):
            group_aggregate(CSV_COMMA, group_by=["department"], aggregations=[])


if __name__ == "__main__":
    unittest.main()
