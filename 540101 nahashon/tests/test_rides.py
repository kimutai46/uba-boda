import os
import tempfile
import unittest

os.environ['DATABASE_URL'] = 'sqlite:///test_uber_boda.db'

from app import app, db


class RideFlowTestCase(unittest.TestCase):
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

    def test_passenger_can_request_and_rider_can_accept(self):
        passenger_payload = {
            'phone': '+254700000010',
            'password': 'Pass@123',
            'first_name': 'Passenger',
            'last_name': 'Tester',
            'user_type': 'passenger'
        }
        rider_payload = {
            'phone': '+254700000011',
            'password': 'Pass@123',
            'first_name': 'Rider',
            'last_name': 'Tester',
            'user_type': 'rider',
            'license_number': 'LIC123',
            'motorcycle_reg': 'KAA123A',
            'motorcycle_model': 'Boxer'
        }

        reg_passenger = self.client.post('/api/auth/register', json=passenger_payload)
        reg_rider = self.client.post('/api/auth/register', json=rider_payload)
        self.assertEqual(reg_passenger.status_code, 201)
        self.assertEqual(reg_rider.status_code, 201)

        passenger_login = self.client.post('/api/auth/login', json={'phone': passenger_payload['phone'], 'password': passenger_payload['password']})
        rider_login = self.client.post('/api/auth/login', json={'phone': rider_payload['phone'], 'password': rider_payload['password']})
        self.assertEqual(passenger_login.status_code, 200)
        self.assertEqual(rider_login.status_code, 200)

        passenger_token = passenger_login.get_json()['data']['tokens']['access_token']
        rider_token = rider_login.get_json()['data']['tokens']['access_token']

        ride_request = self.client.post('/api/rides/request', headers={'Authorization': f'Bearer {passenger_token}'}, json={
            'pickup_lat': -1.286389,
            'pickup_lng': 36.817223,
            'pickup_address': 'CBD',
            'dropoff_lat': -1.267306,
            'dropoff_lng': 36.813766,
            'dropoff_address': 'Westlands',
            'payment_method': 'cash'
        })
        self.assertEqual(ride_request.status_code, 201)

        open_rides = self.client.get('/api/rides/open', headers={'Authorization': f'Bearer {rider_token}'})
        self.assertEqual(open_rides.status_code, 200)

        ride_id = ride_request.get_json()['data']['ride']['id']
        accept = self.client.put(f'/api/rides/{ride_id}/accept', headers={'Authorization': f'Bearer {rider_token}'})
        self.assertEqual(accept.status_code, 200)

    def test_current_ride_endpoint_returns_latest_active_ride(self):
        passenger_payload = {
            'phone': '+254700000012',
            'password': 'Pass@123',
            'first_name': 'Passenger',
            'last_name': 'Tracker',
            'user_type': 'passenger'
        }
        passenger_reg = self.client.post('/api/auth/register', json=passenger_payload)
        self.assertEqual(passenger_reg.status_code, 201)

        passenger_login = self.client.post('/api/auth/login', json={'phone': passenger_payload['phone'], 'password': passenger_payload['password']})
        passenger_token = passenger_login.get_json()['data']['tokens']['access_token']

        ride_request = self.client.post('/api/rides/request', headers={'Authorization': f'Bearer {passenger_token}'}, json={
            'pickup_lat': -1.286389,
            'pickup_lng': 36.817223,
            'pickup_address': 'CBD',
            'dropoff_lat': -1.267306,
            'dropoff_lng': 36.813766,
            'dropoff_address': 'Westlands',
            'payment_method': 'cash'
        })
        self.assertEqual(ride_request.status_code, 201)

        current_ride = self.client.get('/api/rides/current', headers={'Authorization': f'Bearer {passenger_token}'})
        self.assertEqual(current_ride.status_code, 200)
        self.assertEqual(current_ride.get_json()['data']['ride']['id'], ride_request.get_json()['data']['ride']['id'])


if __name__ == '__main__':
    unittest.main()
