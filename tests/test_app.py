import unittest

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


if __name__ == "__main__":
    unittest.main()
