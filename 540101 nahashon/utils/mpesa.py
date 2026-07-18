import requests
import base64
import json
from datetime import datetime, timedelta
from flask import current_app

class MpesaService:
    """M-Pesa Daraja API integration"""
    
    def __init__(self):
        self.consumer_key = current_app.config.get('MPESA_CONSUMER_KEY')
        self.consumer_secret = current_app.config.get('MPESA_CONSUMER_SECRET')
        self.passkey = current_app.config.get('MPESA_PASSKEY')
        self.shortcode = current_app.config.get('MPESA_SHORTCODE')
        self.environment = current_app.config.get('MPESA_ENVIRONMENT', 'sandbox')
        self.callback_url = current_app.config.get('MPESA_CALLBACK_URL')
        
        # Base URLs
        if self.environment == 'production':
            self.base_url = 'https://api.safaricom.co.ke'
        else:
            self.base_url = 'https://sandbox.safaricom.co.ke'
        
        self.access_token = None
        self.token_expiry = None
    
    def get_access_token(self):
        """Get OAuth access token"""
        if self.access_token and self.token_expiry and datetime.utcnow() < self.token_expiry:
            return self.access_token
        
        auth_string = f"{self.consumer_key}:{self.consumer_secret}"
        auth_encoded = base64.b64encode(auth_string.encode()).decode()
        
        headers = {
            'Authorization': f'Basic {auth_encoded}'
        }
        
        try:
            response = requests.get(
                f"{self.base_url}/oauth/v1/generate?grant_type=client_credentials",
                headers=headers,
                timeout=30
            )
            
            if response.status_code == 200:
                data = response.json()
                self.access_token = data.get('access_token')
                self.token_expiry = datetime.utcnow() + timedelta(seconds=data.get('expires_in', 3600))
                return self.access_token
            else:
                current_app.logger.error(f"M-Pesa token error: {response.text}")
                return None
        except Exception as e:
            current_app.logger.error(f"M-Pesa connection error: {str(e)}")
            return None
    
    def stk_push(self, phone_number, amount, account_reference, transaction_desc=None):
        """Initiate STK Push payment"""
        access_token = self.get_access_token()
        if not access_token:
            return None, "Could not authenticate with M-Pesa"
        
        # Format phone number
        if phone_number.startswith('0'):
            phone_number = '254' + phone_number[1:]
        elif phone_number.startswith('+'):
            phone_number = phone_number[1:]
        
        # Generate timestamp
        timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S')
        
        # Generate password
        password_string = f"{self.shortcode}{self.passkey}{timestamp}"
        password = base64.b64encode(password_string.encode()).decode()
        
        # Prepare request
        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json'
        }
        
        data = {
            'BusinessShortCode': self.shortcode,
            'Password': password,
            'Timestamp': timestamp,
            'TransactionType': 'CustomerPayBillOnline',
            'Amount': str(int(amount)),
            'PartyA': phone_number,
            'PartyB': self.shortcode,
            'PhoneNumber': phone_number,
            'CallBackURL': self.callback_url,
            'AccountReference': account_reference or 'UberBoda',
            'TransactionDesc': transaction_desc or 'Payment for ride'
        }
        
        try:
            response = requests.post(
                f"{self.base_url}/mpesa/stkpush/v1/processrequest",
                headers=headers,
                json=data,
                timeout=30
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get('ResponseCode') == '0':
                    return {
                        'checkout_request_id': result.get('CheckoutRequestID'),
                        'merchant_request_id': result.get('MerchantRequestID'),
                        'result_code': 0,
                        'result_desc': 'Success'
                    }, None
                else:
                    return None, result.get('ResponseDescription', 'Payment failed')
            else:
                return None, f"M-Pesa API error: {response.status_code}"
                
        except Exception as e:
            current_app.logger.error(f"M-Pesa STK Push error: {str(e)}")
            return None, "Could not process M-Pesa payment"
    
    def query_status(self, checkout_request_id):
        """Query STK Push transaction status"""
        access_token = self.get_access_token()
        if not access_token:
            return None, "Could not authenticate with M-Pesa"
        
        timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S')
        
        password_string = f"{self.shortcode}{self.passkey}{timestamp}"
        password = base64.b64encode(password_string.encode()).decode()
        
        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json'
        }
        
        data = {
            'BusinessShortCode': self.shortcode,
            'Password': password,
            'Timestamp': timestamp,
            'CheckoutRequestID': checkout_request_id
        }
        
        try:
            response = requests.post(
                f"{self.base_url}/mpesa/stkpushquery/v1/query",
                headers=headers,
                json=data,
                timeout=30
            )
            
            if response.status_code == 200:
                result = response.json()
                return {
                    'result_code': result.get('ResultCode'),
                    'result_desc': result.get('ResultDesc'),
                    'mpesa_receipt': result.get('MpesaReceiptNumber'),
                    'status': 'paid' if result.get('ResultCode') == '0' else 'failed'
                }, None
            else:
                return None, f"M-Pesa API error: {response.status_code}"
                
        except Exception as e:
            current_app.logger.error(f"M-Pesa query error: {str(e)}")
            return None, "Could not query payment status"