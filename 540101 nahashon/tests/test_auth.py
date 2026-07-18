import unittest

from app import app, db


class AuthFlowTestCase(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.app.config.update(TESTING=True)
        self.client = self.app.test_client()
        with self.app.app_context():
            db.drop_all()
            db.create_all()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def test_duplicate_email_registration_still_succeeds(self):
        first = self.client.post('/api/auth/register', json={
            'phone': '+254700000020',
            'password': 'Pass@123',
            'first_name': 'John',
            'last_name': 'Kamau',
            'user_type': 'passenger',
            'email': 'johnkamau6@gmail.com'
        })
        self.assertEqual(first.status_code, 201)

        second = self.client.post('/api/auth/register', json={
            'phone': '+254700000021',
            'password': 'Pass@123',
            'first_name': 'Peter',
            'last_name': 'Mwangi',
            'user_type': 'rider',
            'email': 'johnkamau6@gmail.com',
            'license_number': 'LIC123',
            'motorcycle_reg': 'KAA123A',
            'motorcycle_model': 'Boxer'
        })

        self.assertEqual(second.status_code, 201)
        body = second.get_json()
        self.assertIsNone(body['data']['user']['email'])


if __name__ == '__main__':
    unittest.main()
