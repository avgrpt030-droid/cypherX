import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app

class CheckoutTests(unittest.TestCase):
    def setUp(self):
        app_module = __import__("app")
        app_module.BUG_MODE = False
        self.client = TestClient(app)
        mock = patch("app.notify_cypherx")
        mock.start()
        self.addCleanup(mock.stop)

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)

    def test_checkout_success(self):
        response = self.client.post("/checkout", json={"cart_id": "test-1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1499)

    def test_checkout_does_not_crash_when_cart_is_missing(self):
        # This is the regression requirement: absent cart data must not create a 500.
        app_module = __import__("app")
        app_module.BUG_MODE = True
        response = self.client.post("/checkout", json={"cart_id": "test-2"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"], "Cart unavailable")

if __name__ == "__main__":
    unittest.main()
