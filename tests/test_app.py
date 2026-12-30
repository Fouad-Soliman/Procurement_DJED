import unittest
from datetime import date
from unittest import mock

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None

import engine

APP = str(engine.DATA.parent / "app.py")


def compare():
    import app
    app.start_state()
    app.compare_page()


def try_request():
    import app
    app.start_state()
    app.try_page()


def documents():
    import app
    app.start_state()
    app.documents_page()


def shown(app):
    return "\n".join(m.value for m in app.markdown)


@unittest.skipIf(AppTest is None, "Streamlit is not installed")
class App(unittest.TestCase):
    def test_every_request_shows_its_route_and_quotes(self):
        for with_edit in (False, True):
            data = engine.load(with_edit)
            for request in data["requests"]:
                with self.subTest(request=request["request_id"], with_edit=with_edit):
                    app = AppTest.from_file(APP, default_timeout=20)
                    app.query_params["request"] = request["request_id"]
                    app.session_state["with_edit"] = with_edit
                    app.run()
                    self.assertFalse(app.exception)
                    text = shown(app)
                    decision = engine.review(data, request)
                    for item in decision["evidence"]:
                        self.assertIn(f"“{item['quote']}”", text)
                    for reading in decision["readings"]:
                        self.assertIn("#### " + " → ".join(reading["route"]), text)

    def test_comparisons(self):
        app = AppTest.from_function(compare, default_timeout=20)
        for choice, counts in (("Policy edit", ["3", "3", "18"]), ("Deciding date", ["4", "1", "19"]),
                               ("First version", ["1", "0", "23"])):
            with self.subTest(choice):
                app.session_state["comparison"] = choice
                app.run()
                self.assertFalse(app.exception)
                self.assertEqual([m.value for m in app.metric], counts)

    def test_settling_both_questions_decides_the_trial_request(self):
        app = AppTest.from_function(try_request, default_timeout=20).run()
        self.assertIn("Possible route", [c.value for c in app.caption])
        app.selectbox(key="date_basis").set_value("approved")
        app.selectbox(key="memo_authority").set_value("binding").run()
        self.assertFalse(app.exception)
        self.assertIn("Approval route", [c.value for c in app.caption])
        self.assertIn("#### Line Manager", [m.value for m in app.markdown])

    def test_documents(self):
        app = AppTest.from_function(documents, default_timeout=20).run()
        for index in range(5):
            app.selectbox[0].select_index(index).run()
            self.assertFalse(app.exception)


@unittest.skipIf(AppTest is None, "Streamlit is not installed")
class AppBehaviour(unittest.TestCase):
    def page(self, function):
        return AppTest.from_function(function, default_timeout=20).run()

    def test_amended_trial_request(self):
        app = self.page(try_request)
        app.checkbox[1].check().run()
        self.assertFalse(app.exception)
        self.assertIn("EGP 60,000 → 70,000", "\n".join(m.value for m in app.markdown))

    def test_unapproved_trial_request(self):
        app = self.page(try_request)
        app.checkbox[2].uncheck().run()
        self.assertFalse(app.exception)
        self.assertIn("Not yet approved", app.info[0].value)

    def test_trial_dates_out_of_order_are_refused(self):
        app = self.page(try_request)
        app.date_input[1].set_value(date(2025, 8, 1)).run()
        self.assertFalse(app.exception)
        self.assertIn("on or after the submission date", app.error[0].value)
        self.assertNotIn("Possible route", [c.value for c in app.caption])

    def test_trial_in_dollars_is_not_decided(self):
        app = self.page(try_request)
        next(s for s in app.selectbox if s.label == "Currency").set_value("USD").run()
        self.assertIn("exchange rate", app.warning[0].value)

    def test_status_filter_and_empty_result(self):
        app = AppTest.from_file(APP, default_timeout=20)
        app.session_state["status_filter"] = "disputed"
        app.run()
        self.assertEqual(len(app.dataframe[0].value), 6)
        app.selectbox(key="date_basis").set_value("submitted")
        app.selectbox(key="memo_authority").set_value("binding").run()
        self.assertFalse(app.exception)
        self.assertIn("No requests have this result", app.info[0].value)

    def test_memo_authority_comparison(self):
        app = AppTest.from_function(compare, default_timeout=20)
        app.session_state["comparison"] = "Memo authority"
        app.run()
        self.assertEqual([m.value for m in app.metric], ["3", "0", "21"])

    def test_inconsistent_data_shows_an_error_and_no_decision(self):
        app = AppTest.from_file(APP, default_timeout=20)
        with mock.patch.object(engine, "load", side_effect=engine.DataError("changed clause")):
            app.run()
        self.assertFalse(app.exception)
        self.assertIn("no decision is shown", app.error[0].value)


if __name__ == "__main__":
    unittest.main()
