from django.test import TestCase
from unittest.mock import patch


class GetWeatherViewTests(TestCase):
	def test_get_weather_missing_params_returns_400(self):
		resp = self.client.get('/get-weather/')
		self.assertEqual(resp.status_code, 400)

	@patch('myapp.views.urllib.request.urlopen')
	def test_get_weather_success_renders_template(self, mock_urlopen):
		# Prepare fake API response JSON
		fake_json = {
			"hourly": {
				"temperature_2m": [25],
				"relativehumidity_2m": [60],
				"precipitation": [0.3]
			}
		}

		class FakeResp:
			def __enter__(self):
				return self

			def __exit__(self, exc_type, exc, tb):
				return False

			def read(self):
				return json_bytes

		import json
		json_bytes = json.dumps(fake_json).encode('utf-8')

		mock_urlopen.return_value = FakeResp()

		resp = self.client.get('/get-weather/', {'lat': '12.34', 'lon': '56.78'})
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		self.assertIn('Temperature', content)
		self.assertIn('Humidity', content)
		self.assertIn('Precipitation', content)

	@patch('myapp.views.urllib.request.urlopen')
	def test_get_weather_json_success_returns_json(self, mock_urlopen):
		fake_json = {
			"hourly": {
				"temperature_2m": [21],
				"relativehumidity_2m": [55],
				"precipitation": [0.0]
			}
		}

		class FakeResp:
			def __enter__(self):
				return self

			def __exit__(self, exc_type, exc, tb):
				return False

			def read(self):
				return json_bytes

		import json
		json_bytes = json.dumps(fake_json).encode('utf-8')

		mock_urlopen.return_value = FakeResp()

		resp = self.client.get('/get-weather/', {'lat': '50.0', 'lon': '8.0', 'format': 'json'})
		self.assertEqual(resp.status_code, 200)
		self.assertEqual(resp.json(), {'temperature': 21, 'humidity': 55, 'precipitation': 0.0})

	@patch('myapp.views.urllib.request.urlopen')
	def test_get_weather_by_city_renders_pretty_template(self, mock_urlopen):
		# first call: geocoding response, second call: weather response
		geo_json = {"results": [{"latitude": 12.34, "longitude": 56.78, "name": "TestCity"}]}
		weather_json = {"hourly": {"temperature_2m": [19], "relativehumidity_2m": [74], "precipitation": [1.2]}}

		class FakeResp:
			def __init__(self, payload):
				self._payload = payload
			def __enter__(self):
				return self
			def __exit__(self, exc_type, exc, tb):
				return False
			def read(self):
				import json
				return json.dumps(self._payload).encode('utf-8')

		mock_urlopen.side_effect = [FakeResp(geo_json), FakeResp(weather_json)]

		resp = self.client.get('/get-weather/', {'city': 'TestCity'})
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		self.assertIn('Weather for TestCity', content)
		self.assertIn('Temperature', content)

	@patch('myapp.views.urllib.request.urlopen')
	def test_get_weather_city_not_found(self, mock_urlopen):
		# geocoding returns no results
		geo_json = {"results": []}

		class FakeResp:
			def __enter__(self):
				return self
			def __exit__(self, exc_type, exc, tb):
				return False
			def read(self):
				import json
				return json.dumps(geo_json).encode('utf-8')

		mock_urlopen.return_value = FakeResp()

		resp = self.client.get('/get-weather/', {'city': 'NoSuchCity'})
		self.assertEqual(resp.status_code, 400)

	@patch('myapp.views.urllib.request.urlopen')
	def test_recommend_crop_by_latlon(self, mock_urlopen):
		weather_json = {"hourly": {"temperature_2m": [31], "relativehumidity_2m": [40], "precipitation": [0.0]}}

		class FakeResp:
			def __enter__(self):
				return self
			def __exit__(self, exc_type, exc, tb):
				return False
			def read(self):
				import json
				return json.dumps(weather_json).encode('utf-8')

		mock_urlopen.return_value = FakeResp()

		resp = self.client.get('/recommend-crop/', {'lat': '12.0', 'lon': '77.0'})
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		# The hot/dry rule recommends Sorghum, Millet, Groundnut
		self.assertIn('Sorghum', content)

	@patch('myapp.views.urllib.request.urlopen')
	def test_recommend_crop_by_city(self, mock_urlopen):
		geo_json = {"results": [{"latitude": 12.34, "longitude": 56.78, "name": "CityX"}]}
		weather_json = {"hourly": {"temperature_2m": [18], "relativehumidity_2m": [72], "precipitation": [3.0]}}

		class FakeResp:
			def __init__(self, payload):
				self._payload = payload
			def __enter__(self):
				return self
			def __exit__(self, exc_type, exc, tb):
				return False
			def read(self):
				import json
				return json.dumps(self._payload).encode('utf-8')

		mock_urlopen.side_effect = [FakeResp(geo_json), FakeResp(weather_json)]

		resp = self.client.get('/recommend-crop/', {'city': 'CityX'})
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		self.assertIn('Recommended crops for CityX', content)

	@patch('myapp.views.urllib.request.urlopen')
	def test_market_prices_by_latlon(self, mock_urlopen):
		# weather response only
		weather_json = {"hourly": {"temperature_2m": [31], "relativehumidity_2m": [40], "precipitation": [0.0]}}

		class FakeResp:
			def __enter__(self):
				return self
			def __exit__(self, exc_type, exc, tb):
				return False
			def read(self):
				import json
				return json.dumps(weather_json).encode('utf-8')

		mock_urlopen.return_value = FakeResp()

		resp = self.client.get('/market-prices/', {'lat': '12.0', 'lon': '77.0'})
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		# should list at least one recommended crop name
		self.assertTrue('Sorghum' in content or 'Maize' in content or 'Rice' in content)

	@patch('myapp.views.urllib.request.urlopen')
	def test_market_prices_by_city(self, mock_urlopen):
		geo_json = {"results": [{"latitude": 12.34, "longitude": 56.78, "name": "MarketCity"}]}
		weather_json = {"hourly": {"temperature_2m": [18], "relativehumidity_2m": [72], "precipitation": [3.0]}}

		class FakeResp:
			def __init__(self, payload):
				self._payload = payload
			def __enter__(self):
				return self
			def __exit__(self, exc_type, exc, tb):
				return False
			def read(self):
				import json
				return json.dumps(self._payload).encode('utf-8')

		mock_urlopen.side_effect = [FakeResp(geo_json), FakeResp(weather_json)]

		resp = self.client.get('/market-prices/', {'city': 'MarketCity'})
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		self.assertIn('Market prices for top crops', content)

	@patch('myapp.views.urllib.request.urlopen')
	def test_market_prices_uses_provider_when_configured(self, mock_urlopen):
		# simulate weather then provider responses (one per crop)
		weather_json = {"hourly": {"temperature_2m": [21], "relativehumidity_2m": [55], "precipitation": [0.0]}}
		provider_json = {"price": 1234.56}

		class FakeResp:
			def __init__(self, payload):
				self._payload = payload
			def __enter__(self):
				return self
			def __exit__(self, exc_type, exc, tb):
				return False
			def read(self):
				import json
				return json.dumps(self._payload).encode('utf-8')

		# first call: weather, subsequent calls: provider for each crop (3 crops)
		mock_urlopen.side_effect = [FakeResp(weather_json), FakeResp(provider_json), FakeResp(provider_json), FakeResp(provider_json)]

		from django.conf import settings
		settings.MARKET_API_URL = 'http://fake-provider.test/api'

		resp = self.client.get('/market-prices/', {'lat': '12.0', 'lon': '77.0'})
		self.assertEqual(resp.status_code, 200)
		content = resp.content.decode('utf-8')
		# provider price present
		self.assertIn('₹ 1234.56', content)

	def test_recommend_crop_smart_missing_params(self):
		# Missing city & lat/lon should return 400
		resp = self.client.post('/recommend-crop/api/smart/', {})
		self.assertEqual(resp.status_code, 400)

	@patch('myapp.views.urllib.request.urlopen')
	def test_recommend_crop_smart_by_city_and_photo(self, mock_urlopen):
		# geocode then weather
		geo_json = {"results": [{"latitude": 12.34, "longitude": 56.78, "name": "SmartCity"}]}
		weather_json = {"hourly": {"temperature_2m": [22], "relativehumidity_2m": [65], "precipitation": [1.0]}}

		class FakeResp:
			def __init__(self, payload):
				self._payload = payload
			def __enter__(self):
				return self
			def __exit__(self, exc_type, exc, tb):
				return False
			def read(self):
				import json
				return json.dumps(self._payload).encode('utf-8')

		mock_urlopen.side_effect = [FakeResp(geo_json), FakeResp(weather_json)]

		# create a tiny dummy file to attach (not a real image — the server will fallback gracefully if Pillow missing)
		from io import BytesIO
		fb = BytesIO(b"notactuallyanimage")
		fb.name = 'soil.jpg'

		resp = self.client.post('/recommend-crop/api/smart/', {'city': 'SmartCity', 'photo': fb})
		self.assertEqual(resp.status_code, 200)
		data = resp.json()
		# check presence of keys and that recommended crops list exists
		self.assertIn('recommendations', data)
		self.assertIn('weather', data)
		self.assertIn('soil', data)
