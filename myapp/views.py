# myapp/views.py
from django.shortcuts import render
from django.http import (
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseServerError,
    JsonResponse,
)
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings

import urllib.request
import urllib.parse
import json
import random
import io
import base64
import math
from django.contrib.auth import get_user_model, login as auth_login, logout as auth_logout
from django.shortcuts import redirect
from django.utils import timezone
from django.core.mail import send_mail
import datetime
from .models import OTPCode

# Chatbot engine (lazy init)
_CHAT_GEN = None
_CHAT_TYPE = None  # "transformers" or "hf_inference"

# Lazy ML model loader for crop prediction
_CROP_MODEL = None
_CROP_LE = None
_CROP_FEATURES = None

def _load_crop_model():
    global _CROP_MODEL, _CROP_LE, _CROP_FEATURES
    if _CROP_MODEL is not None:
        return True
    try:
        import joblib
        import os
        model_path = os.path.join(os.path.dirname(__file__), 'ml', 'model.pkl')
        if not os.path.exists(model_path):
            return False
        obj = joblib.load(model_path)
        _CROP_MODEL = obj.get('model')
        _CROP_LE = obj.get('label_encoder')
        _CROP_FEATURES = obj.get('features')
        return True
    except Exception:
        _CROP_MODEL = None
        _CROP_LE = None
        _CROP_FEATURES = None
        return False


# Lazy image model loader
_IMAGE_MODEL = None
_IMAGE_LE = None

def _load_image_model():
    global _IMAGE_MODEL, _IMAGE_LE
    if _IMAGE_MODEL is not None:
        return True
    try:
        import joblib, os
        model_path = os.path.join(os.path.dirname(__file__), 'ml', 'soil_image_model.pkl')
        if not os.path.exists(model_path):
            return False
        obj = joblib.load(model_path)
        _IMAGE_MODEL = obj.get('model')
        _IMAGE_LE = obj.get('le')
        return True
    except Exception:
        _IMAGE_MODEL = None
        _IMAGE_LE = None
        return False

# Try to import Twilio (optional). If not present, set flag so app doesn't crash.
try:
    from twilio.twiml.voice_response import VoiceResponse, Gather
    from twilio.twiml.messaging_response import MessagingResponse
    from twilio.rest import Client as TwilioClient
    _TWILIO_AVAILABLE = True
except Exception:
    VoiceResponse = None
    Gather = None
    MessagingResponse = None
    TwilioClient = None
    _TWILIO_AVAILABLE = False


# ---------------------------
# DASHBOARD + BLOG
# ---------------------------
def dashboard(request):
    """Render main dashboard (static HTML)."""
    return render(request, "html_templates/dashboard.html")

def about(request):
    return render(request, "html_templates/about.html")

def blog(request):
    """Render blog page."""
    return render(request, "html_templates/blog.html")


# ---------------------------
# WEATHER (Open-Meteo)
# ---------------------------
def get_weather(request):
    """
    GET params:
      - lat & lon   OR
      - city
      - format=json (optional) to return JSON
    """
    latitude = request.GET.get("lat")
    longitude = request.GET.get("lon")
    city = request.GET.get("city")

    # If city provided, geocode via open-meteo geocoding endpoint
    if city and (not latitude or not longitude):
        try:
            geocode_url = (
                "https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                + urllib.parse.quote_plus(city)
            )
            with urllib.request.urlopen(geocode_url, timeout=6) as resp:
                gdata = json.loads(resp.read().decode("utf-8"))
                results = gdata.get("results") or []
                if not results:
                    return HttpResponseBadRequest("City not found")
                latitude = results[0]["latitude"]
                longitude = results[0]["longitude"]
                # normalized city name
                city = results[0].get("name", city)
        except Exception:
            return HttpResponseServerError("Failed to geocode city")

    if not latitude or not longitude:
        return HttpResponseBadRequest("Provide lat & lon or ?city=")

    # Build open-meteo URL
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={latitude}&longitude={longitude}"
        f"&hourly=temperature_2m,relativehumidity_2m,precipitation"
    )
    try:
        with urllib.request.urlopen(url, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return HttpResponseServerError("Failed to fetch weather from API")

    # Basic extraction (first hourly sample)
    try:
        weather_info = {
            "temperature": data["hourly"]["temperature_2m"][0],
            "humidity": data["hourly"]["relativehumidity_2m"][0],
            "precipitation": data["hourly"]["precipitation"][0],
        }
    except Exception:
        return HttpResponseServerError("Unexpected weather response format")

    # JSON mode for AJAX
    if request.GET.get("format") == "json":
        return JsonResponse(weather_info)

    # Render a page
    if city:
        return render(request, "html_templates/weather_by_city.html", {"weather": weather_info, "city": city})
    return render(request, "html_templates/weather.html", {"weather": weather_info})


def _fetch_weather(latitude, longitude):
    """Helper used by other endpoints (raises on failure)."""
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={latitude}&longitude={longitude}"
        f"&hourly=temperature_2m,relativehumidity_2m,precipitation"
    )
    with urllib.request.urlopen(url, timeout=6) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {
        "temperature": data["hourly"]["temperature_2m"][0],
        "humidity": data["hourly"]["relativehumidity_2m"][0],
        "precipitation": data["hourly"]["precipitation"][0],
    }


# ---------------------------
# CROP RECOMMENDATION
# ---------------------------
def _recommend_crops_from_weather(temp, humidity, precip):
    """Simple rule-based recommendations (example)."""
    if temp >= 30 and precip < 2 and humidity < 55:
        return ["Sorghum", "Millet", "Groundnut"]
    if 20 <= temp < 30 and 30 <= humidity <= 80:
        return ["Maize", "Soybean", "Cotton"]
    if precip >= 5:
        return ["Rice", "Taro", "Sugarcane"]
    if temp < 20 and humidity >= 60:
        return ["Potato", "Tea", "Barley"]
    return ["Maize", "Beans", "Seasonal Vegetables"]


def _analyze_soil_image(file_obj):
    """Return a small analysis dict for a soil photo.

    Uses Pillow (if installed) to compute average color and a simple dryness score.
    Falls back to a safe default if Pillow isn't available.
    """
    try:
        from PIL import Image
    except Exception:
        # Pillow not available — return neutral default
        return {"dominant_color": "#8b5a2b", "brightness": 130, "dryness": 0.5, "label": "unknown"}

    try:
        img = Image.open(file_obj).convert("RGB")
        # downsize for fast average color calculation
        img = img.resize((64, 64))
        pixels = list(img.getdata())
        r = sum(p[0] for p in pixels) / len(pixels)
        g = sum(p[1] for p in pixels) / len(pixels)
        b = sum(p[2] for p in pixels) / len(pixels)
        brightness = (r + g + b) / 3

        # dryness heuristic: soils that are low in green and higher in red channel tend to be drier
        dryness = min(max((r - g) / 255.0 + (brightness / 255.0 - 0.5), 0.0), 1.0)

        # convert to hex for UI preview
        hexcol = '#{:02x}{:02x}{:02x}'.format(int(r), int(g), int(b))
        label = 'dry' if dryness > 0.6 else ('moist' if dryness < 0.35 else 'moderate')

        # If we have a trained image model, try predicting a soil type label and attach confidence
        try:
            if _load_image_model() and _IMAGE_MODEL is not None:
                # extract same features used in training
                # small helper for histogram features
                import numpy as np
                small = img.resize((128, 128))
                arr = np.array(small)
                feats = []
                bins = 16
                for ch in range(3):
                    hist, _ = np.histogram(arr[:, :, ch], bins=bins, range=(0, 255))
                    hist = hist.astype(float)
                    if hist.sum():
                        hist = hist / hist.sum()
                    feats.extend(hist.tolist())
                feats.append(arr.mean() / 255.0)
                import numpy as _np
                pred_idx = _IMAGE_MODEL.predict(_np.array([feats]))
                label_pred = _IMAGE_LE.inverse_transform(pred_idx)[0] if _IMAGE_LE is not None else None
                # try to get probability if supported
                prob = None
                try:
                    if hasattr(_IMAGE_MODEL, 'predict_proba'):
                        prob = float(_IMAGE_MODEL.predict_proba(_np.array([feats]))[0].max())
                except Exception:
                    prob = None
                return {"dominant_color": hexcol, "brightness": round(brightness, 1), "dryness": round(dryness, 2), "label": label, "predicted_type": label_pred, "confidence": prob}
        except Exception:
            # If any prediction error occurs, ignore and fall back to heuristic
            pass

        return {"dominant_color": hexcol, "brightness": round(brightness, 1), "dryness": round(dryness, 2), "label": label}
    except Exception:
        return {"dominant_color": "#8b5a2b", "brightness": 130, "dryness": 0.5, "label": "unknown"}


def _recommend_crops_from_weather_and_soil(temp, humidity, precip, soil_info):
    """A tiny rule-based combined recommender that also looks at simple soil dryness.

    Uses existing logic but biases towards drought-tolerant or wet-soil crops depending on the soil.
    """
    base_recs = _recommend_crops_from_weather(temp, humidity, precip)
    try:
        dryness = float(soil_info.get('dryness', 0.5))
    except Exception:
        dryness = 0.5

    # If image suggests dry soil, favour drought-tolerant crops
    if dryness >= 0.6:
        # promote drought-adapted crops higher in the list
        strong = [c for c in base_recs if c in ("Sorghum", "Millet", "Groundnut", "Millet")]
        if strong:
            # merge deduped: strong first, then remaining base_recs
            recs = strong + [c for c in base_recs if c not in strong]
            return recs

    # If soil is moist and precipitation is high, bias towards water-loving crops
    if dryness <= 0.35 or precip >= 5:
        water_crops = [c for c in base_recs if c in ("Rice", "Taro", "Sugarcane")]
        if water_crops:
            recs = water_crops + [c for c in base_recs if c not in water_crops]
            return recs

    # If we have a trained model available, try using it. Map inputs into feature vector expected by model.
    if _load_crop_model() and _CROP_MODEL is not None and _CROP_FEATURES:
        try:
            # Build a dict of features
            feat = {}
            # numeric features: names we used in training
            numeric_cols = ['Soil pH', 'Soil Moisture Level', 'Erosion Risk', 'Rainfall Last (24h)', 'Rainfall Deviation', 'Temperature (°C)', 'Humidity %']
            feat['Soil pH'] = float(soil_info.get('pH', soil_info.get('ph', soil_info.get('brightness', 6.0)))) if soil_info else 6.0
            feat['Soil Moisture Level'] = float(soil_info.get('moisture', soil_info.get('soil_moisture', 20))) if soil_info else 20
            feat['Erosion Risk'] = float(soil_info.get('erosion_risk', 3)) if soil_info else 3
            feat['Rainfall Last (24h)'] = float(precip)
            # rainfall deviation not available from weather API — keep as 0
            feat['Rainfall Deviation'] = 0
            feat['Temperature (°C)'] = float(temp)
            feat['Humidity %'] = float(humidity)

            # one-hot soil types
            soil_type = (soil_info.get('type') if soil_info and isinstance(soil_info.get('type'), str) else soil_info.get('label') if soil_info and isinstance(soil_info.get('label'), str) else None)
            # Construct X vector in same feature order
            x = []
            for name in _CROP_FEATURES:
                if name in feat:
                    x.append(feat[name])
                elif name.startswith('soil_'):
                    # crude match by string presence
                    k = name.replace('soil_', '')
                    val = 1 if soil_type and k.lower() in soil_type.lower() else 0
                    x.append(val)
                else:
                    x.append(0)

            import numpy as np
            pred = _CROP_MODEL.predict(np.array([x]))
            if _CROP_LE:
                pred_label = _CROP_LE.inverse_transform(pred)[0]
                # return top result and include base_recs as fallback context
                if pred_label:
                    # Put ML pick first then follow with base_recs, removing duplicates
                    picks = [pred_label] + [c for c in base_recs if c != pred_label]
                    return picks
        except Exception:
            # If model fails, fall back to heuristic
            pass

    # default
    return base_recs


def recommend_crop(request):
    """
    Accepts ?city=Name OR ?lat=...&lon=... and returns a crop recommendation page.
    """
    latitude = request.GET.get("lat")
    longitude = request.GET.get("lon")
    city = request.GET.get("city")

    # If city given, geocode
    if city and (not latitude or not longitude):
        try:
            geocode_url = (
                "https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                + urllib.parse.quote_plus(city)
            )
            with urllib.request.urlopen(geocode_url, timeout=6) as g:
                gdata = json.loads(g.read().decode("utf-8"))
                results = gdata.get("results") or []
                if not results:
                    return HttpResponseBadRequest("City not found")
                latitude = results[0]["latitude"]
                longitude = results[0]["longitude"]
                city = results[0].get("name", city)
        except Exception:
            return HttpResponseServerError("Failed to geocode city")

    if not latitude or not longitude:
        return HttpResponseBadRequest("Provide lat & lon or city parameter")

    try:
        weather = _fetch_weather(latitude, longitude)
    except Exception:
        return HttpResponseServerError("Failed to fetch weather for recommendations")

    recommendations = _recommend_crops_from_weather(weather["temperature"], weather["humidity"], weather["precipitation"])

    explanation = (
        f"Temp: {weather['temperature']}°C, Humidity: {weather['humidity']}%, "
        f"Precipitation: {weather['precipitation']} mm — recommendations via simple rules."
    )

    return render(
        request,
        "html_templates/crop_recommendation.html",
        {"city": city or f"{latitude},{longitude}", "weather": weather, "recommendations": recommendations, "explanation": explanation},
    )


@csrf_exempt
def recommend_crop_smart(request):
    """API endpoint that accepts a soil photo + city and returns recommendations combining weather + photo analysis.

    POST form-data fields:
      - photo: file (image)
      - city: city name (optional if lat/lon provided)
      - lat, lon optional

    Returns JSON: { city, weather, soil, recommendations, explanation }
    """
    if request.method not in ("POST", "GET"):
        return JsonResponse({"error": "POST required"}, status=405)

    # accept both querystring or form-data for city/coords
    city = request.POST.get('city') or request.GET.get('city')
    latitude = request.POST.get('lat') or request.GET.get('lat')
    longitude = request.POST.get('lon') or request.GET.get('lon')

    # try to find an uploaded file
    photo = None
    if hasattr(request, 'FILES') and request.FILES.get('photo'):
        photo = request.FILES['photo']

    if city and (not latitude or not longitude):
        try:
            geocode_url = (
                "https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                + urllib.parse.quote_plus(city)
            )
            with urllib.request.urlopen(geocode_url, timeout=6) as resp:
                gdata = json.loads(resp.read().decode("utf-8"))
                results = gdata.get("results") or []
                if not results:
                    return JsonResponse({"error": "City not found"}, status=400)
                latitude = results[0]["latitude"]
                longitude = results[0]["longitude"]
                city = results[0].get("name", city)
        except Exception:
            return JsonResponse({"error": "Failed to geocode city"}, status=500)

    if not latitude or not longitude:
        return JsonResponse({"error": "Provide lat & lon or city parameter"}, status=400)

    # fetch weather
    try:
        weather = _fetch_weather(latitude, longitude)
    except Exception:
        return JsonResponse({"error": "Weather fetch failed"}, status=500)

    # analyze photo if provided
    soil_info = None
    if photo:
        try:
            soil_info = _analyze_soil_image(photo)
        except Exception:
            soil_info = {"label": "unknown", "dominant_color": None, "dryness": 0.5}

    # fallback: if no photo, use neutral soil
    if soil_info is None:
        soil_info = {"label": "not_provided", "dominant_color": "#8b5a2b", "dryness": 0.5}

    recommendations = _recommend_crops_from_weather_and_soil(weather['temperature'], weather['humidity'], weather['precipitation'], soil_info)

    explanation = (
        f"Temp: {weather['temperature']}°C, Humidity: {weather['humidity']}%, Precipitation: {weather['precipitation']} mm. "
        f"Soil appears {soil_info.get('label')} (dryness={soil_info.get('dryness')}). Recommendations combine simple heuristics from weather + soil image analysis."
    )

    # If photo provided, include tiny base64 preview so UI can show it (thumb size)
    img_preview = None
    try:
        if photo:
            # create a small thumbnail preview
            try:
                from PIL import Image
                img = Image.open(photo)
                img.thumbnail((250, 250))
                buff = io.BytesIO()
                img.save(buff, format='JPEG', quality=70)
                img_preview = 'data:image/jpeg;base64,' + base64.b64encode(buff.getvalue()).decode('ascii')
            except Exception:
                img_preview = None
    except Exception:
        img_preview = None

    return JsonResponse({
        'city': city or f"{latitude},{longitude}",
        'weather': weather,
        'soil': soil_info,
        'image_preview': img_preview,
        'recommendations': recommendations,
        'explanation': explanation,
    })


# ---------------------------
# MARKET PRICES (demo)
# ---------------------------
def _fetch_market_prices_demo(crops):
    """Return synthetic but plausible prices for demo purposes."""
    results = {}
    for crop in crops:
        base = 1200
        if "Rice" in crop or "Maize" in crop:
            base = 1800
        if "Soy" in crop or "Groundnut" in crop:
            base = 3500
        if "Tea" in crop:
            base = 200
        if "Vegetable" in crop or "Bean" in crop:
            base = 1200
        results[crop] = round(base * (0.8 + random.random() * 0.6), 2)
    return results


def market_prices(request):
    """
    Provide market price page for crops recommended for location (demo data).
    Accepts ?city= or ?lat=&lon=
    """
    latitude = request.GET.get("lat")
    longitude = request.GET.get("lon")
    city = request.GET.get("city")

    if city and (not latitude or not longitude):
        try:
            geocode_url = (
                "https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                + urllib.parse.quote_plus(city)
            )
            with urllib.request.urlopen(geocode_url, timeout=6) as g:
                gdata = json.loads(g.read().decode("utf-8"))
                results = gdata.get("results") or []
                if not results:
                    return HttpResponseBadRequest("City not found")
                latitude = results[0]["latitude"]
                longitude = results[0]["longitude"]
                city = results[0].get("name", city)
        except Exception:
            return HttpResponseServerError("Failed to geocode city")

    if not latitude or not longitude:
        return HttpResponseBadRequest("Provide lat & lon or city")

    try:
        weather = _fetch_weather(latitude, longitude)
    except Exception:
        return HttpResponseServerError("Weather fetch failed")

    crops = _recommend_crops_from_weather(weather["temperature"], weather["humidity"], weather["precipitation"])

    # If a market provider is configured, query it per-crop. Otherwise use demo generator
    MARKET_API = getattr(settings, 'MARKET_API_URL', None)
    prices = {}
    if MARKET_API:
        try:
            for c in crops:
                provider_url = f"{MARKET_API}?crop={urllib.parse.quote_plus(c)}"
                try:
                    with urllib.request.urlopen(provider_url, timeout=6) as resp2:
                        pdata = json.loads(resp2.read().decode('utf-8'))
                        # provider may return {'price': number} or other structure
                        price_val = None
                        if isinstance(pdata, dict):
                            price_val = pdata.get('price') or pdata.get('value') or pdata.get('price_value')
                        if price_val is None:
                            # fall back to demo for this crop
                            prices[c] = _fetch_market_prices_demo([c]).get(c)
                        else:
                            prices[c] = round(float(price_val), 2)
                except Exception:
                    prices[c] = _fetch_market_prices_demo([c]).get(c)
        except Exception:
            # any provider error: fall back to demo prices
            prices = _fetch_market_prices_demo(crops)
    else:
        prices = _fetch_market_prices_demo(crops)

    items = [{"crop": c, "price": prices.get(c)} for c in crops]
    return render(request, "html_templates/market_prices.html", {"city": city or f"{latitude},{longitude}", "items": items})


def analysis_page(request):
    """Render the analysis UI page where charts will be shown.

    The page uses JS to call the analysis_api endpoint and render charts.
    """
    return render(request, "html_templates/analysis.html")


def analysis_api(request):
    """Return aggregated data for UI analysis in JSON.

    Accepts: GET or POST with ?city=Name or ?lat=..&lon=..
    Response JSON: { city, weather, recommendations, prices }
    """
    latitude = request.GET.get("lat") or request.POST.get("lat")
    longitude = request.GET.get("lon") or request.POST.get("lon")
    city = request.GET.get("city") or request.POST.get("city")

    # If city provided but no coords, geocode like other handlers
    if city and (not latitude or not longitude):
        try:
            geocode_url = (
                "https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                + urllib.parse.quote_plus(city)
            )
            with urllib.request.urlopen(geocode_url, timeout=6) as resp:
                gdata = json.loads(resp.read().decode("utf-8"))
                results = gdata.get("results") or []
                if not results:
                    return JsonResponse({"error": "City not found"}, status=400)
                latitude = results[0]["latitude"]
                longitude = results[0]["longitude"]
                city = results[0].get("name", city)
        except Exception:
            return JsonResponse({"error": "Failed to geocode city"}, status=500)

    if not latitude or not longitude:
        return JsonResponse({"error": "Provide lat & lon or city parameter"}, status=400)

    try:
        weather = _fetch_weather(latitude, longitude)
    except Exception:
        return JsonResponse({"error": "Weather fetch failed"}, status=500)

    recommended = _recommend_crops_from_weather(weather["temperature"], weather["humidity"], weather["precipitation"])
    prices = _fetch_market_prices_demo(recommended)

    return JsonResponse({
        "city": city or f"{latitude},{longitude}",
        "weather": weather,
        "recommendations": recommended,
        "prices": prices,
    })


# ---------------------------
# STEP 1 — USSD HANDLER
# ---------------------------
@csrf_exempt
def ussd_handler(request):
    """
    USSD endpoint: receives POST with 'text' parameter (e.g., from Africa's Talking or other USSD gateway).
    Reply should be plain text starting with CON or END.
    """
    text = request.POST.get("text", "")
    menu = text.split("*") if text is not None else []

    if text == "" or text is None:
        response = (
            "CON Welcome to AgriSathi\n"
            "1. Weather\n"
            "2. Crop Recommendation\n"
            "3. Market Prices\n"
            "4. Send SMS Summary"
        )
        return HttpResponse(response, content_type="text/plain")

    # Simple static demo responses (you can wire these to real logic)
    if menu[0] == "1":
        # Example: return END with weather summary
        return HttpResponse("END Weather today: 24°C, Humidity 78%, Light Rain", content_type="text/plain")

    if menu[0] == "2":
        return HttpResponse("END Recommended: Rice, Ginger, Turmeric", content_type="text/plain")

    if menu[0] == "3":
        return HttpResponse("END Market Prices: Rice ₹38/kg, Ginger ₹92/kg", content_type="text/plain")

    if menu[0] == "4":
        # Typically you'd trigger an SMS send here
        return HttpResponse("END SMS Summary sent to your number.", content_type="text/plain")

    return HttpResponse("END Invalid option", content_type="text/plain")


# ---------------------------
# STEP 2 — Twilio Voice (IVR) & SMS
# ---------------------------

@csrf_exempt
def voice_handler(request):
    """
    Twilio webhook for voice calls. Must be configured in Twilio console to point to /voice/.
    If Twilio or credentials are missing, returns a polite XML that says service unavailable.
    """
    # If Twilio helper missing, return simple XML explaining that Twilio isn't configured
    if not _TWILIO_AVAILABLE:
        xml = '<?xml version="1.0" encoding="UTF-8"?><Response><Say>Voice service currently unavailable. Server not configured for Twilio.</Say></Response>'
        return HttpResponse(xml, content_type="text/xml")

    # Build TwiML
    resp = VoiceResponse()
    digits = request.POST.get("Digits", "")

    # If no digits => present menu (Gather)
    if not digits:
        gather = Gather(num_digits=1, action="/voice/", method="POST")
        gather.say(
            "Welcome to Agri Sathi Voice Assistant. "
            "Press 1 for Weather. "
            "Press 2 for Crop Recommendations. "
            "Press 3 for Market Prices. "
            "Press 4 to receive an SMS summary."
        )
        resp.append(gather)
        resp.say("No input received. Goodbye.")
        return HttpResponse(str(resp), content_type="text/xml")

    # Handle choices
    if digits == "1":
        resp.say("Today's weather is 24 degrees Celsius with light rain.")
        resp.hangup()
    elif digits == "2":
        resp.say("Recommended crops: Rice, Ginger and Turmeric.")
        resp.hangup()
    elif digits == "3":
        resp.say("Market prices: Rice thirty eight rupees per kilogram. Ginger ninety two rupees per kilogram.")
        resp.hangup()
    elif digits == "4":
        resp.say("We will now send an SMS summary to your phone.")
        # Redirect to SMS summary endpoint to perform send
        resp.redirect("/summary-sms/", method="POST")
    else:
        resp.say("Invalid choice. Goodbye.")
        resp.hangup()

    return HttpResponse(str(resp), content_type="text/xml")


@csrf_exempt
def sms_summary(request):
    """
    Send SMS summary via Twilio if available & configured.
    Twilio expects the 'From' parameter (caller number) in webhook POST when called from the voice redirect,
    but you can POST phone=<number> to this endpoint to test.
    """
    # If Twilio not installed or settings not provided, return graceful message
    if not _TWILIO_AVAILABLE:
        resp = MessagingResponse()
        resp.message("SMS service not available on server (twilio package missing).")
        return HttpResponse(str(resp), content_type="text/xml")

    # Get phone number: prefer explicit 'phone' param, else Twilio's 'From'
    phone = request.POST.get("phone") or request.POST.get("From") or request.GET.get("phone")
    if not phone:
        # return TwiML telling caller we couldn't find number
        resp = MessagingResponse()
        resp.message("No phone number provided to send SMS summary.")
        return HttpResponse(str(resp), content_type="text/xml")

    # Ensure credentials in settings
    TWILIO_SID = getattr(settings, "TWILIO_SID", None)
    TWILIO_AUTH = getattr(settings, "TWILIO_AUTH", None)
    TWILIO_PHONE = getattr(settings, "TWILIO_PHONE", None)

    if not (TWILIO_SID and TWILIO_AUTH and TWILIO_PHONE):
        resp = MessagingResponse()
        resp.message("Twilio not configured on server. Please set TWILIO_SID, TWILIO_AUTH and TWILIO_PHONE in settings.")
        return HttpResponse(str(resp), content_type="text/xml")

    # Send SMS (catch errors)
    try:
        client = TwilioClient(TWILIO_SID, TWILIO_AUTH)
        body_text = (
            "AgriSathi Summary:\n"
            "Weather: 24°C, Light Rain\n"
            "Crops: Rice, Ginger, Turmeric\n"
            "Market: Rice ₹38/kg, Ginger ₹92/kg"
        )
        message = client.messages.create(body=body_text, from_=TWILIO_PHONE, to=phone)
    except Exception as e:
        resp = MessagingResponse()
        resp.message(f"Failed to send SMS: {str(e)}")
        return HttpResponse(str(resp), content_type="text/xml")

    resp = MessagingResponse()
    resp.message("Your AgriSathi summary has been sent!")
    return HttpResponse(str(resp), content_type="text/xml")

# ---------------------------------------------------------
#  STEP 3 — UI Simulation Handler
# ---------------------------------------------------------

@csrf_exempt
def simulate_interaction(request):
    """
    Handles the UI form that allows manual testing of:
    - USSD Simulation
    - Voice Call Simulation
    - SMS Summary Sending
    """

    if request.method != "POST":
        return HttpResponse("Invalid request method", status=405)

    phone = request.POST.get("phone")
    action = request.POST.get("action")

    # --- USSD Simulation ---
    if action == "ussd":
        # Return sample USSD menu (string output)
        response_text = (
            "USSD Simulation for " + phone + "\n\n"
            "1. Weather Today: 24°C, Light Rain\n"
            "2. Recommended Crops: Rice, Ginger, Turmeric\n"
            "3. Market Prices: Rice ₹38/kg, Ginger ₹92/kg\n"
            "4. SMS Summary Sent\n"
        )
        return HttpResponse(response_text, content_type="text/plain")

    # --- Voice Simulation ---
    elif action == "voice":
        # We return XML because Twilio Voice expects XML
        xml_response = """
        <Response>
            <Say>Hello! This is AgriSathi Voice Assistant testing mode.</Say>
            <Say>Weather today is twenty four degrees with light rain.</Say>
            <Say>Recommended crops are Rice, Ginger and Turmeric.</Say>
            <Say>Goodbye!</Say>
        </Response>
        """
        return HttpResponse(xml_response, content_type="text/xml")

    # --- SMS Summary ---
    elif action == "sms":
        # No Twilio call here — just simulate a success message
        return HttpResponse(f"SMS Summary sent to {phone}")

    # --- Invalid Option ---
    return HttpResponse("Invalid action", status=400)


# ---------------------------
# Chatbot page + API
# ---------------------------
def chatbot_page(request):
    """Render the chatbot UI page."""
    return render(request, "html_templates/chatbot.html")


# ---------------------------
# OTP Login Views
# ---------------------------
def login_request(request):
    """Render login page and handle both email/password and OTP-based authentication."""
    if request.method == 'GET':
        return render(request, 'html_templates/login.html')
    
    # Check if this is OTP request or password login
    email = request.POST.get('email', '').strip()
    password = request.POST.get('password', '').strip()
    use_otp = request.POST.get('use_otp', '').strip()
    
    if not email:
        return render(request, 'html_templates/login.html', {
            'error': 'Please provide your email address.'
        })
    
    if '@' not in email or '.' not in email:
        return render(request, 'html_templates/login.html', {
            'error': 'Please enter a valid email address.'
        })
    
    # OTP Login (Forgot Password)
    if use_otp == 'true':
        # Create OTP and send via email
        otp = OTPCode.create_code(email, minutes_valid=10)
        
        # Send OTP via email
        subject = 'Your AgriSathi Login Code'
        message = f'''Hello,

Your AgriSathi one-time login code is: {otp.code}

This code will expire in 10 minutes at {otp.expiry.strftime("%I:%M %p")}.

If you didn't request this code, please ignore this email.

Best regards,
AgriSathi Team'''
        
        try:
            send_mail(
                subject, 
                message, 
                getattr(settings, 'DEFAULT_FROM_EMAIL', 'no-reply@agrisathi.com'), 
                [email],
                fail_silently=False
            )
            request.session['otp_sent'] = True
        except Exception as e:
            return render(request, 'html_templates/login.html', {
                'error': 'Failed to send OTP email. Please check your email address and try again.'
            })
        
        # Redirect to verify page
        request.session['otp_contact'] = email
        return redirect('verify_otp')
    
    # Password Login
    else:
        if not password:
            return render(request, 'html_templates/login.html', {
                'error': 'Please provide your password.'
            })
        
        from django.contrib.auth import authenticate
        
        # Try to authenticate with email as username
        user = authenticate(request, username=email, password=password)
        
        if user is not None:
            if user.is_active:
                auth_login(request, user)
                # Redirect to dashboard or next page
                next_url = request.GET.get('next', 'dashboard')
                return redirect(next_url)
            else:
                return render(request, 'html_templates/login.html', {
                    'error': 'Your account has been disabled. Please contact support.'
                })
        else:
            # Check if user exists but password is wrong
            User = get_user_model()
            user_exists = User.objects.filter(username=email).exists()
            
            if user_exists:
                return render(request, 'html_templates/login.html', {
                    'error': 'Invalid password. Please try again or use "Forgot Password?" to login with OTP.'
                })
            else:
                return render(request, 'html_templates/login.html', {
                    'error': 'No account found with this email. Please sign up first.'
                })


def verify_otp(request):
    """Verify OTP code supplied by user and log them in (creates user if missing)."""
    contact = request.session.get('otp_contact')
    if request.method == 'GET':
        return render(request, 'html_templates/verify_otp.html', {'contact': contact})

    code = request.POST.get('code', '').strip()
    if not contact or not code:
        return render(request, 'html_templates/verify_otp.html', {
            'error': 'Missing contact or code', 
            'contact': contact
        })

    try:
        otp = OTPCode.objects.filter(
            contact=contact, 
            code=code, 
            is_used=False
        ).order_by('-created_at').first()
    except Exception:
        otp = None

    if not otp or otp.is_expired():
        return render(request, 'html_templates/verify_otp.html', {
            'error': 'Invalid or expired code. Please request a new code.', 
            'contact': contact
        })

    # mark used
    otp.mark_used()

    # Create or get a user for this contact (username is the email/contact)
    User = get_user_model()
    try:
        user, created = User.objects.get_or_create(
            username=contact, 
            defaults={
                'email': contact if '@' in contact else '',
                'is_active': True
            }
        )
        
        # If user was just created via OTP, they don't have a password yet
        # They can set one later through profile settings
        if created:
            # Generate a random unusable password for security
            user.set_unusable_password()
            user.save()
            
    except Exception as e:
        return render(request, 'html_templates/verify_otp.html', {
            'error': f'Error creating user account: {str(e)}', 
            'contact': contact
        })
    
    # Log in the user
    user.backend = 'django.contrib.auth.backends.ModelBackend'
    auth_login(request, user)

    # Clean up session
    try:
        del request.session['otp_contact']
    except Exception:
        pass

    # Redirect to dashboard
    next_url = request.GET.get('next', 'dashboard')
    return redirect(next_url)


def logout_view(request):
    """Log out the current user and redirect to dashboard."""
    auth_logout(request)
    return redirect('dashboard')


def signup_view(request):
    """Simple signup view for creating new accounts with email/password."""
    if request.method == 'GET':
        return render(request, 'html_templates/signup.html')
    
    # POST: Create new user
    email = request.POST.get('email', '').strip()
    password = request.POST.get('password', '').strip()
    password_confirm = request.POST.get('password_confirm', '').strip()
    
    if not email or not password:
        return render(request, 'html_templates/signup.html', {
            'error': 'Email and password are required.'
        })
    
    if password != password_confirm:
        return render(request, 'html_templates/signup.html', {
            'error': 'Passwords do not match.'
        })
    
    if len(password) < 6:
        return render(request, 'html_templates/signup.html', {
            'error': 'Password must be at least 6 characters long.'
        })
    
    # Check if user already exists
    User = get_user_model()
    if User.objects.filter(username=email).exists():
        return render(request, 'html_templates/signup.html', {
            'error': 'An account with this email already exists. Please login instead.'
        })
    
    try:
        # Create new user
        user = User.objects.create_user(
            username=email,
            email=email,
            password=password
        )
        user.is_active = True
        user.save()
        
        # Log them in automatically
        user.backend = 'django.contrib.auth.backends.ModelBackend'
        auth_login(request, user)
        
        # Redirect to dashboard
        return redirect('dashboard')
        
    except Exception as e:
        return render(request, 'html_templates/signup.html', {
            'error': f'Error creating account: {str(e)}'
        })


@csrf_exempt
def chatbot_api(request):
    """Simple JSON API that accepts { message: string } and returns { reply: string }.

    Behavior:
      - If transformers is installed we use a local generator pipeline (lazy init).
      - Otherwise, if settings.HF_API_KEY is set we call the Hugging Face Inference API.
      - Otherwise return a helpful message explaining missing configuration.
    """
    global _CHAT_GEN, _CHAT_TYPE

    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    try:
        payload = json.loads(request.body.decode("utf-8"))
        message = (payload.get("message") or "").strip()
        # history: optional list of { role: 'user'|'assistant', content: '...' }
        history = payload.get("history") or []
        # Normalize and ensure reasonable size - keep only last 10 entries
        if not isinstance(history, list):
            history = []
        # sanitize items
        normalized_history = []
        for item in history[-10:]:
            if isinstance(item, dict) and item.get('role') in ('user', 'assistant') and isinstance(item.get('content'), str):
                normalized_history.append({'role': item['role'], 'content': item['content']})
            elif isinstance(item, str):
                # treat raw strings as user messages
                normalized_history.append({'role': 'user', 'content': item})
        history = normalized_history
    except Exception:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    if not message:
        return JsonResponse({"error": "Empty message"}, status=400)

    # Try transformers if available
    if _CHAT_GEN is None:
        try:
            # lazy import to avoid startup dependency
            from transformers import pipeline

            # use a small text-generation model for demo (keeps download small-ish)
            _CHAT_GEN = pipeline("text-generation", model=getattr(settings, 'CHAT_MODEL', 'microsoft/DialoGPT-small'))
            _CHAT_TYPE = 'transformers'
        except Exception:
            _CHAT_GEN = None

    # If local transformers available
    if _CHAT_TYPE == 'transformers' and _CHAT_GEN is not None:
        try:
            # Build prompt from history + user message
            # For simple local generators we concatenate: "User: ...\nAssistant: ..." style
            prompt_parts = []
            for h in history:
                role = h.get('role')
                content = h.get('content')
                if role == 'user':
                    prompt_parts.append(f"User: {content}")
                else:
                    prompt_parts.append(f"Assistant: {content}")
            prompt_parts.append(f"User: {message}\nAssistant:")
            prompt = "\n".join(prompt_parts)

            raw = _CHAT_GEN(prompt, max_length=150, do_sample=True, num_return_sequences=1)
            reply = raw[0].get('generated_text', '')
            # strip repeated user input if model echos it (best-effort)
            if reply.startswith(message):
                reply = reply[len(message):].strip()
            if not reply:
                reply = "Sorry — couldn't generate a response right now."
            return JsonResponse({"reply": reply})
        except Exception as e:
            return JsonResponse({"reply": f"Error generating response: {str(e)}"})

    # Prefer OpenAI if configured (user-provided key)
    openai_key = getattr(settings, 'OPENAI_API_KEY', None)
    if openai_key:
        try:
            # lazy import so the project doesn't require openai at startup
            import openai as _openai

            _openai.api_key = openai_key
            # use chat completions endpoint
            model = getattr(settings, 'OPENAI_CHAT_MODEL', 'gpt-3.5-turbo')
            # system prompt is configurable via CHATBOT_SYSTEM_PROMPT; default is a general assistant
            system_prompt = getattr(settings, 'CHATBOT_SYSTEM_PROMPT', 'You are a helpful, friendly conversational assistant.')
            # Build messages from system prompt + history + new message
            messages = [{'role': 'system', 'content': system_prompt}]
            for h in history:
                # accept only user/assistant roles
                if h.get('role') in ('user', 'assistant'):
                    messages.append({'role': h['role'], 'content': h.get('content', '')})
            messages.append({'role': 'user', 'content': message})

            resp = _openai.ChatCompletion.create(
                model=model,
                messages=messages,
                max_tokens=300,
                temperature=0.7,
            )
            reply = resp['choices'][0]['message']['content'].strip()
            return JsonResponse({'reply': reply})
        except Exception as e:
            # If OpenAI call fails, include a meaningful fallback message
            return JsonResponse({"reply": f"OpenAI request failed: {str(e)}"})

    # Fallback to Hugging Face Inference API if configured
    hf_key = getattr(settings, 'HF_API_KEY', None)
    if hf_key:
        try:
            import requests as _req

            hf_model = getattr(settings, 'HF_INFERENCE_MODEL', 'gpt2')
            headers = {"Authorization": f"Bearer {hf_key}", "Content-Type": "application/json"}
            # For HF inference build a single input string from history then user message
            convo_lines = []
            for h in history:
                role = h.get('role')
                content = h.get('content')
                if role == 'user':
                    convo_lines.append(f"User: {content}")
                else:
                    convo_lines.append(f"Assistant: {content}")
            convo_lines.append(f"User: {message}\nAssistant:")
            data = {"inputs": "\n".join(convo_lines)}

            # Try the classic inference endpoint; if deprecated (410) or fails, try the Router endpoint
            url1 = f"https://api-inference.huggingface.co/models/{hf_model}"
            try:
                r = _req.post(url1, headers=headers, json=data, timeout=30)
                # if HF replies with 410 or other error, move to router fallback
                if r.status_code == 410:
                    raise _req.exceptions.HTTPError("deprecated endpoint: 410")
                r.raise_for_status()
                out = r.json()
            except Exception:
                url2 = f"https://router.huggingface.co/models/{hf_model}"
                r2 = _req.post(url2, headers=headers, json=data, timeout=30)
                r2.raise_for_status()
                out = r2.json()
            # HF API returns [{'generated_text': '...'}] for text-generation models
            if isinstance(out, list) and out and isinstance(out[0], dict):
                # common HF response for text-generation: [{'generated_text': '...'}]
                reply = out[0].get('generated_text') or out[0].get('generated_text', '')
                if isinstance(reply, str) and reply.strip():
                    return JsonResponse({"reply": reply.strip()})
            # some models return {'error': '...'} or other structure
            # try to string-concat any available string
            if isinstance(out, dict):
                # try choices or generated_text
                if 'generated_text' in out:
                    return JsonResponse({"reply": out['generated_text']})
                # last-resort stringified output
                return JsonResponse({"reply": str(out)})
        except Exception as e:
            return JsonResponse({"reply": f"HF inference failed: {str(e)}"})

    # final fallback: lightweight built-in responses so the chatbot always replies and acts conversational
    # Provide simple keyword-based answers and helpful guidance when the heavy engine is not configured.
    msg_low = message.lower()
    if any(w in msg_low for w in ("hello", "hi", "hey")):
        return JsonResponse({"reply": "Hi there — I'm AgriSathi bot (light mode). I can chat about many topics: ask me anything. Try 'tell me a joke', 'give me a simple farming tip', or 'what's the weather in Shillong?'."})

    if any(w in msg_low for w in ("recommend", "what to plant", "which crop", "which crops", "plant")):
        # basic helpful suggestions without location
        return JsonResponse({"reply": "I can recommend crops based on location and weather — try the 'Recommend crops' feature on the dashboard or ask me for a quick suggestion. For example: Rice, Millets, Pulses, Ginger, Turmeric."})

    if "weather" in msg_low:
        return JsonResponse({"reply": "To get weather, use the 'Get my weather' button or the /get-weather/ endpoint with ?city= or ?lat=&lon=. This demo uses Open-Meteo for weather lookups — I can also help explain weather terms if you ask."})

    if any(w in msg_low for w in ("market", "price", "prices")):
        return JsonResponse({"reply": "Market prices are available via the Market Prices page. I can also provide a demo price list for recommended crops if you say 'show me market prices' or open the Market Prices feature."})

    # last-resort: small-talk and basic conversational replies
    if any(phrase in msg_low for phrase in ("tell me a joke", "joke", "make me laugh")):
        return JsonResponse({"reply": "Why did the scarecrow win an award? Because he was outstanding in his field. 😄"})

    if any(phrase in msg_low for phrase in ("who are you", "what is your name", "your name")):
        return JsonResponse({"reply": "I'm AgriSathi — a lightweight demo chatbot. I can chat about many topics, answer simple questions, or point you to features in this app."})

    if any(phrase in msg_low for phrase in ("how are you", "how's it going", "how are you doing")):
        return JsonResponse({"reply": "I'm a small demo chatbot running on your server — I'm doing fine, thanks! How can I help you today?"})

    if any(phrase in msg_low for phrase in ("help", "what can you do", "capabilities")):
        return JsonResponse({"reply": "I can answer simple questions, give short tips, and help you navigate the app. For full conversational AI, set OPENAI_API_KEY or HF_API_KEY in settings/.env or install transformers locally."})

    # if short input, echo + friendly hint
    short = message.strip()
    if len(short) <= 80:
        return JsonResponse({"reply": f"You said: '{short}'. I can chat in basic mode. Ask me for a joke, help, or to recommend crops and market prices."})

    # default final fallback
    return JsonResponse({
        "reply": (
            "Thanks — I don't have a large LLM configured here, but I can hold short conversations. "
            "To enable a more capable conversational model, either install 'transformers' (and a local model) in your venv, or set OPENAI_API_KEY / HF_API_KEY in settings/.env to use a hosted model."
        )
    })


# ---------------------------
# TERRAIN ANALYSIS & LANDSLIDE RISK
# ---------------------------
def terrain_analysis_page(request):
    """Render the terrain analysis UI page."""
    return render(request, 'html_templates/terrain_analysis.html')


@csrf_exempt
def terrain_analysis_api(request):
    """
    API endpoint for terrain and landslide risk analysis.
    Expects POST with JSON: { "latitude": float, "longitude": float, "radius": int (optional, meters) }
    Returns elevation data, slope calculations, and risk assessment.
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    
    try:
        data = json.loads(request.body.decode('utf-8'))
        lat = float(data.get('latitude'))
        lon = float(data.get('longitude'))
        radius = int(data.get('radius', 500))  # default 500m radius
    except Exception as e:
        return JsonResponse({'error': f'Invalid input: {str(e)}'}, status=400)
    
    # Generate grid of points around the location
    points = _generate_elevation_grid(lat, lon, radius)
    
    # Call Open-Elevation API
    elevation_data = _fetch_elevations(points)
    
    if not elevation_data:
        return JsonResponse({'error': 'Failed to fetch elevation data'}, status=500)
    
    # Calculate slopes and risk scores
    analysis = _analyze_terrain_risk(elevation_data, lat, lon)
    
    return JsonResponse(analysis)


def _generate_elevation_grid(center_lat, center_lon, radius_meters, grid_size=5):
    """
    Generate a grid of lat/lon points around the center location.
    Returns list of {"latitude": lat, "longitude": lon} dicts.
    """
    # Approximate degrees per meter (varies by latitude)
    meters_per_degree_lat = 111320
    meters_per_degree_lon = 111320 * abs(math.cos(math.radians(center_lat)))
    
    lat_step = radius_meters / meters_per_degree_lat / (grid_size - 1) * 2
    lon_step = radius_meters / meters_per_degree_lon / (grid_size - 1) * 2
    
    points = []
    for i in range(grid_size):
        for j in range(grid_size):
            lat = center_lat - radius_meters / meters_per_degree_lat + i * lat_step
            lon = center_lon - radius_meters / meters_per_degree_lon + j * lon_step
            points.append({"latitude": round(lat, 6), "longitude": round(lon, 6)})
    
    return points


def _fetch_elevations(points):
    """
    Call Open-Elevation API to get elevations for list of points.
    API: POST https://api.open-elevation.com/api/v1/lookup
    Body: {"locations": [{"latitude": lat, "longitude": lon}, ...]}
    """
    import math
    
    try:
        url = 'https://api.open-elevation.com/api/v1/lookup'
        payload = {"locations": points}
        
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'}
        )
        
        with urllib.request.urlopen(req, timeout=15) as response:
            result = json.loads(response.read().decode('utf-8'))
            return result.get('results', [])
            
    except Exception as e:
        print(f"Open-Elevation API error: {str(e)}")
        return None


def _analyze_terrain_risk(elevation_data, center_lat, center_lon):
    """
    Analyze elevation data to calculate slopes, identify high-risk zones,
    and provide field selection guidance.
    """
    import math
    
    if not elevation_data or len(elevation_data) < 2:
        return {
            'error': 'Insufficient elevation data',
            'center_elevation': 0,
            'risk_level': 'unknown'
        }
    
    # Find center point elevation
    center_elevation = None
    min_dist = float('inf')
    
    for point in elevation_data:
        lat_diff = point['latitude'] - center_lat
        lon_diff = point['longitude'] - center_lon
        dist = math.sqrt(lat_diff**2 + lon_diff**2)
        
        if dist < min_dist:
            min_dist = dist
            center_elevation = point['elevation']
    
    # Calculate slopes between adjacent points
    slopes = []
    max_slope = 0
    avg_elevation = sum(p['elevation'] for p in elevation_data) / len(elevation_data)
    elevation_range = max(p['elevation'] for p in elevation_data) - min(p['elevation'] for p in elevation_data)
    
    for i, point in enumerate(elevation_data):
        # Calculate slope to nearby points
        for other in elevation_data[i+1:]:
            lat_diff = abs(point['latitude'] - other['latitude'])
            lon_diff = abs(point['longitude'] - other['longitude'])
            
            # Approximate distance in meters
            meters_per_degree = 111320
            distance = math.sqrt((lat_diff * meters_per_degree)**2 + 
                               (lon_diff * meters_per_degree * math.cos(math.radians(point['latitude'])))**2)
            
            if distance > 0:
                elevation_diff = abs(point['elevation'] - other['elevation'])
                slope_degrees = math.degrees(math.atan(elevation_diff / distance))
                slopes.append(slope_degrees)
                max_slope = max(max_slope, slope_degrees)
    
    avg_slope = sum(slopes) / len(slopes) if slopes else 0
    
    # Risk scoring
    risk_score = 0
    risk_factors = []
    
    # Factor 1: Steep slopes (>15° is concerning, >25° is high risk)
    if max_slope > 25:
        risk_score += 40
        risk_factors.append(f"Very steep slopes detected ({max_slope:.1f}°)")
    elif max_slope > 15:
        risk_score += 25
        risk_factors.append(f"Moderate steep slopes ({max_slope:.1f}°)")
    
    if avg_slope > 20:
        risk_score += 20
        risk_factors.append(f"High average slope ({avg_slope:.1f}°)")
    elif avg_slope > 10:
        risk_score += 10
        risk_factors.append(f"Elevated average slope ({avg_slope:.1f}°)")
    
    # Factor 2: High elevation variation
    if elevation_range > 100:
        risk_score += 25
        risk_factors.append(f"Large elevation changes ({elevation_range:.0f}m)")
    elif elevation_range > 50:
        risk_score += 15
        risk_factors.append(f"Moderate elevation variation ({elevation_range:.0f}m)")
    
    # Factor 3: Erosion risk based on slope + variation
    if max_slope > 15 and elevation_range > 50:
        risk_score += 15
        risk_factors.append("High erosion and landslide potential")
    
    # Determine risk level
    if risk_score >= 70:
        risk_level = 'critical'
        risk_label = 'Critical Risk'
        recommendation = 'AVOID planting here. High landslide/erosion risk. Consider terracing or alternative locations.'
    elif risk_score >= 50:
        risk_level = 'high'
        risk_label = 'High Risk'
        recommendation = 'Not recommended for farming. If necessary, use extensive terracing and erosion control.'
    elif risk_score >= 30:
        risk_level = 'moderate'
        risk_label = 'Moderate Risk'
        recommendation = 'Proceed with caution. Use contour planting, terracing, and proper drainage.'
    elif risk_score >= 15:
        risk_level = 'low'
        risk_label = 'Low Risk'
        recommendation = 'Suitable for farming with basic erosion control measures.'
    else:
        risk_level = 'safe'
        risk_label = 'Safe'
        recommendation = 'Good location for farming. Minimal landslide/erosion risk.'
    
    # Safe field selection guidance
    safe_zones = []
    vulnerable_zones = []
    
    for point in elevation_data:
        # Calculate local slope
        local_slopes = []
        for other in elevation_data:
            if other != point:
                lat_diff = abs(point['latitude'] - other['latitude'])
                lon_diff = abs(point['longitude'] - other['longitude'])
                meters_per_degree = 111320
                distance = math.sqrt((lat_diff * meters_per_degree)**2 + 
                                   (lon_diff * meters_per_degree * math.cos(math.radians(point['latitude'])))**2)
                
                if distance > 0 and distance < 200:  # Only nearby points
                    elevation_diff = abs(point['elevation'] - other['elevation'])
                    slope = math.degrees(math.atan(elevation_diff / distance))
                    local_slopes.append(slope)
        
        avg_local_slope = sum(local_slopes) / len(local_slopes) if local_slopes else 0
        
        zone_data = {
            'latitude': point['latitude'],
            'longitude': point['longitude'],
            'elevation': point['elevation'],
            'slope': round(avg_local_slope, 2)
        }
        
        if avg_local_slope < 10:
            safe_zones.append(zone_data)
        elif avg_local_slope > 20:
            vulnerable_zones.append(zone_data)
    
    return {
        'center_location': {
            'latitude': center_lat,
            'longitude': center_lon,
            'elevation': center_elevation
        },
        'terrain_metrics': {
            'average_elevation': round(avg_elevation, 2),
            'elevation_range': round(elevation_range, 2),
            'max_slope': round(max_slope, 2),
            'average_slope': round(avg_slope, 2)
        },
        'risk_assessment': {
            'risk_score': risk_score,
            'risk_level': risk_level,
            'risk_label': risk_label,
            'risk_factors': risk_factors,
            'recommendation': recommendation
        },
        'field_guidance': {
            'safe_zones_count': len(safe_zones),
            'vulnerable_zones_count': len(vulnerable_zones),
            'safe_zones': safe_zones[:5],  # Top 5 safe zones
            'vulnerable_zones': vulnerable_zones[:5]  # Top 5 vulnerable zones
        },
        'elevation_grid': elevation_data
    }


def contact_page(request):
    """Render the contact us page"""
    return render(request, 'html_templates/contact.html')


def contact_submit(request):
    """Handle contact form submission"""
    if request.method == 'POST':
        try:
            full_name = request.POST.get('fullName', '')
            email = request.POST.get('email', '')
            phone = request.POST.get('phone', '')
            subject = request.POST.get('subject', '')
            message = request.POST.get('message', '')
            
            # Here you can add logic to save to database or send email
            # For now, just return success
            
            # Optional: Send email notification
            # send_mail(
            #     f'Contact Form: {subject}',
            #     f'From: {full_name} ({email})\nPhone: {phone}\n\nMessage:\n{message}',
            #     email,
            #     ['support@agrisathi.com'],
            #     fail_silently=True,
            # )
            
            return JsonResponse({
                'success': True,
                'message': 'Thank you for contacting us! We will get back to you soon.'
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': str(e)
            }, status=400)
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'}, status=405)
