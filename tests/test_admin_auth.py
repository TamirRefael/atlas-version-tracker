import unittest

from tests.base import AtlasTestCase


class AdminAuthTestCase(AtlasTestCase):
    def test_process_mutations_require_admin(self):
        requests = (
            ("post", "/api/processes", {"process_name": "חסום", "system_ids": []}),
            ("put", "/api/processes/1", {"process_name": "חסום", "system_ids": []}),
            ("post", "/api/processes/1/duplicate", None),
            ("delete", "/api/processes/1", None),
        )
        for method, path, payload in requests:
            with self.subTest(path=path):
                response = getattr(self.client, method)(path, json=payload)
                self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get("/api/scripts").status_code, 404)


    def test_admin_login_rate_limit_and_missing_configuration(self):
        for _attempt in range(4):
            self.assertEqual(
                self.client.post(
                    "/api/admin/login", json={"password": "wrong"}
                ).status_code,
                401,
            )
        self.assertEqual(
            self.client.post(
                "/api/admin/login", json={"password": "wrong"}
            ).status_code,
            429,
        )

        fresh_limiter = type(
            self.app.extensions["admin_login_limiter"]
        )()
        self.app.extensions["admin_login_limiter"] = fresh_limiter
        self.app.config["ADMIN_PASSWORD"] = ""
        response = self.client.post(
            "/api/admin/login", json={"password": "anything"}
        )
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
