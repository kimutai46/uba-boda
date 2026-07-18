document.addEventListener('DOMContentLoaded', function () {
  // Known Nairobi locations (mirrors backend GPSService.NAIROBI_ZONES) used for
  // manual location entry when a Google Maps key isn't configured.
  var NAIROBI_PLACES = {
    'CBD': { lat: -1.286389, lng: 36.817223 },
    'Nairobi CBD': { lat: -1.286389, lng: 36.817223 },
    'Westlands': { lat: -1.267306, lng: 36.813766 },
    'Kileleshwa': { lat: -1.284444, lng: 36.782778 },
    'Kilimani': { lat: -1.299444, lng: 36.782222 },
    'Ngong Road': { lat: -1.311111, lng: 36.782222 },
    'Mombasa Road': { lat: -1.316667, lng: 36.833333 },
    'Thika Road': { lat: -1.233333, lng: 36.883333 },
    'Juja Road': { lat: -1.283333, lng: 36.866667 },
    'Kasarani': { lat: -1.216667, lng: 36.9 },
    'Ruaka': { lat: -1.2, lng: 36.816667 },
    'Kawangware': { lat: -1.283333, lng: 36.733333 },
    'Uthiru': { lat: -1.266667, lng: 36.716667 },
    'Githurai': { lat: -1.233333, lng: 36.866667 },
    'Donholm': { lat: -1.298611, lng: 36.873611 },
    'Embakasi': { lat: -1.316667, lng: 36.883333 },
    'Syokimau': { lat: -1.35, lng: 36.883333 },
    'Athi River': { lat: -1.366667, lng: 36.95 },
    'Karen': { lat: -1.316667, lng: 36.716667 },
    'Langata': { lat: -1.316667, lng: 36.75 },
    'Kenyatta University': { lat: -1.183333, lng: 36.933333 }
  };

  function findNairobiPlace(text) {
    var needle = String(text || '').trim().toLowerCase();
    if (!needle) return null;
    var exact = Object.keys(NAIROBI_PLACES).find(function (name) { return name.toLowerCase() === needle; });
    if (exact) return NAIROBI_PLACES[exact];
    var partial = Object.keys(NAIROBI_PLACES).find(function (name) {
      return name.toLowerCase().indexOf(needle) !== -1 || needle.indexOf(name.toLowerCase()) !== -1;
    });
    return partial ? NAIROBI_PLACES[partial] : null;
  }

  // Deterministic fallback so an unrecognised but manually typed address still
  // gets a stable, plausible Nairobi coordinate (same text -> same point).
  function approximateGeocode(text) {
    var str = String(text || 'Nairobi');
    var hash = 0;
    for (var i = 0; i < str.length; i++) {
      hash = (hash * 31 + str.charCodeAt(i)) % 100000;
    }
    var latJitter = ((hash % 200) - 100) / 1000; // +/-0.1 deg
    var lngJitter = (((hash * 7) % 200) - 100) / 1000;
    return { lat: -1.2864 + latJitter, lng: 36.8172 + lngJitter };
  }

  function geocodeAddress(text) {
    return findNairobiPlace(text) || approximateGeocode(text);
  }

  function populatePlacesDatalist() {
    var datalist = document.getElementById('nairobiPlacesList');
    if (!datalist || datalist.children.length) return;
    Object.keys(NAIROBI_PLACES).forEach(function (name) {
      var option = document.createElement('option');
      option.value = name;
      datalist.appendChild(option);
    });
  }

  const authTabs = document.querySelectorAll('.auth-tab');
  const authForms = document.querySelectorAll('.auth-form');
  const authMessage = document.getElementById('authMessage');
  const userTypeSelect = document.getElementById('userType');
  const riderFields = document.getElementById('riderFields');
  const pickupAddressInput = document.getElementById('pickupAddress');
  const dropoffAddressInput = document.getElementById('dropoffAddress');
  const mapShell = document.getElementById('mapShell');
  const rideStatusText = document.getElementById('rideStatusText');
  const rideEtaText = document.getElementById('rideEtaText');
  const rideDriverText = document.getElementById('rideDriverText');
  const rideFareText = document.getElementById('rideFareText');
  const rideTrackingText = document.getElementById('rideTrackingText');
  const paymentMethodSelect = document.getElementById('paymentMethod');
  const mpesaPhoneInput = document.getElementById('mpesaPhone');
  const openRidesList = document.getElementById('openRidesList');
  const activeRidePanel = document.getElementById('activeRidePanel');
  const requestRideBtn = document.getElementById('requestRideBtn');
  const setPickupBtn = document.getElementById('setPickupBtn');
  const setDropoffBtn = document.getElementById('setDropoffBtn');

  let pickupLocation = null;
  let dropoffLocation = null;
  let currentRide = null;
  let map = null;
  let pickupMarker = null;
  let dropoffMarker = null;
  let activeLocationTarget = 'pickup';
  let trackingIntervalId = null;

  function showMessage(box, type, message) {
    if (!box) return;
    box.className = 'alert mt-3 mb-0 ' + (type === 'error' ? 'alert-danger' : type === 'success' ? 'alert-success' : 'alert-info');
    box.innerHTML = message;
    box.classList.remove('d-none');
  }

  function showAuthMessage(type, message) {
    if (!authMessage) return;
    authMessage.className = 'alert mt-3 ' + (type === 'error' ? 'alert-danger' : 'alert-success');
    authMessage.innerHTML = message;
    authMessage.classList.remove('d-none');
  }

  authTabs.forEach(function (tab) {
    tab.addEventListener('click', function () {
      authTabs.forEach(function (item) { item.classList.remove('active'); });
      tab.classList.add('active');

      authForms.forEach(function (form) {
        form.classList.toggle('active', form.id === tab.dataset.target);
      });

      if (authMessage) {
        authMessage.classList.add('d-none');
      }
    });
  });

  function toggleRiderFields() {
    if (!riderFields || !userTypeSelect) return;
    const showRiderFields = userTypeSelect.value === 'rider';
    riderFields.classList.toggle('d-none', !showRiderFields);
    const inputs = riderFields.querySelectorAll('input');
    inputs.forEach(function (input) {
      input.required = showRiderFields;
    });
  }

  if (userTypeSelect) {
    userTypeSelect.addEventListener('change', toggleRiderFields);
    toggleRiderFields();
  }

  function persistSession(data) {
    if (data && data.tokens) {
      localStorage.setItem('uberboda_access_token', data.tokens.access_token || '');
      localStorage.setItem('uberboda_refresh_token', data.tokens.refresh_token || '');
    }
    if (data && data.user) {
      localStorage.setItem('uberboda_user', JSON.stringify(data.user));
    }
  }

  function redirectAfterAuth(user) {
    const destination = user && user.user_type === 'rider' ? '/rider-dashboard' : '/dashboard';
    window.location.href = destination;
  }

  function setMapHint() {
    if (!mapShell) return;
    const mapCanvas = document.getElementById('mapCanvas');
    if (!mapCanvas) return;
    mapCanvas.innerHTML = '<div class="map-pulse"></div><div class="map-overlay"><div class="fw-bold">' + (pickupLocation ? 'Pickup set' : 'Live map view') + '</div><div class="small text-muted">' + (pickupLocation && dropoffLocation ? 'Pickup and dropoff are ready for booking.' : pickupLocation ? 'Pickup is selected. Add a dropoff to continue.' : dropoffLocation ? 'Dropoff is selected. Add a pickup to continue.' : 'Type a location or use the preset buttons to plan your ride.') + '</div></div>';
  }

  function setLocation(target, lat, lng, address) {
    const location = { lat: lat, lng: lng };
    if (address) location.address = address;
    if (target === 'pickup') {
      pickupLocation = location;
      if (pickupAddressInput && address) pickupAddressInput.value = address;
    } else {
      dropoffLocation = location;
      if (dropoffAddressInput && address) dropoffAddressInput.value = address;
    }
    setMapHint();
    updateMapMarkers();
  }

  function initializeMap() {
    const mapCanvas = document.getElementById('mapCanvas');
    if (!mapCanvas || map) return;

    map = document.createElement('div');
    map.className = 'map-embedded';
    mapCanvas.innerHTML = '';
    mapCanvas.appendChild(map);

    const nairobiAreas = [
      { name: 'Nairobi CBD', lat: -1.286389, lng: 36.817223, type: 'pickup' },
      { name: 'Westlands', lat: -1.267306, lng: 36.813766, type: 'dropoff' },
      { name: 'Kilimani', lat: -1.2957, lng: 36.7878, type: 'pickup' },
      { name: 'Kibra', lat: -1.3135, lng: 36.7808, type: 'dropoff' },
      { name: 'Embakasi', lat: -1.3135, lng: 36.8998, type: 'dropoff' }
    ];

    const svgMarkup = '<svg viewBox="0 0 600 420" xmlns="http://www.w3.org/2000/svg"><rect width="600" height="420" fill="#fef3c7"/><path d="M40 110 C120 75, 220 85, 300 150 C360 190, 430 220, 540 90" stroke="#f59e0b" stroke-width="10" fill="none" stroke-linecap="round"/><path d="M90 280 C170 250, 260 260, 330 320 C390 370, 470 360, 530 300" stroke="#fbbf24" stroke-width="8" fill="none" stroke-linecap="round"/><circle cx="200" cy="165" r="22" fill="#111827" opacity="0.9"/><circle cx="410" cy="260" r="22" fill="#111827" opacity="0.9"/><circle cx="335" cy="120" r="14" fill="#ef4444"/><circle cx="440" cy="185" r="14" fill="#ef4444"/></svg>';
    map.innerHTML = '<div class="map-pulse"></div><div class="map-overlay"><div class="fw-bold">Nairobi map preview</div><div class="small text-muted">Tap the preset buttons or type a location to set your ride route.</div></div>' + svgMarkup;

    nairobiAreas.forEach(function (area) {
      const pin = document.createElement('button');
      pin.className = 'map-pin-button ' + (area.type === 'pickup' ? 'pickup' : 'dropoff');
      pin.innerHTML = '<span>' + area.name + '</span>';
      pin.addEventListener('click', function () {
        const target = area.type === 'pickup' ? 'pickup' : 'dropoff';
        setLocation(target, area.lat, area.lng, area.name);
        activeLocationTarget = target;
      });
      map.appendChild(pin);
      pin.style.left = (18 + (area.lng - 36.7) * 120) + 'px';
      pin.style.top = (70 + (1.3 - area.lat) * 170) + 'px';
    });
  }

  function haversineKm(lat1, lng1, lat2, lng2) {
    if (![lat1, lng1, lat2, lng2].every(function (v) { return typeof v === 'number'; })) return null;
    var R = 6371;
    var dLat = (lat2 - lat1) * Math.PI / 180;
    var dLng = (lng2 - lng1) * Math.PI / 180;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
      Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  const ACTIVE_RIDE_STATUSES = ['pending', 'searching', 'assigned', 'arrived', 'in_progress'];

  function manageTrackingPolling(ride) {
    const isActive = ride && ACTIVE_RIDE_STATUSES.indexOf(ride.status) !== -1;
    if (isActive && !trackingIntervalId) {
      trackingIntervalId = setInterval(getCurrentRide, 5000);
    } else if (!isActive && trackingIntervalId) {
      clearInterval(trackingIntervalId);
      trackingIntervalId = null;
    }
  }

  let riderBroadcastIntervalId = null;

  function getStoredUser() {
    try {
      return JSON.parse(localStorage.getItem('uberboda_user') || 'null');
    } catch (e) {
      return null;
    }
  }

  function broadcastRiderLocation(ride) {
    const token = localStorage.getItem('uberboda_access_token');
    if (!token || !ride) return;

    function sendCoords(lat, lng) {
      fetch('/api/rides/' + ride.id + '/location', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + String(token).trim() },
        body: JSON.stringify({ lat: lat, lng: lng })
      }).catch(function () {});
    }

    function simulateAndSend() {
      if (!ride.pickup || !ride.dropoff) return;
      const fraction = ride.status === 'in_progress' ? Math.min(1, ((Date.now() / 1000) % 120) / 120) : 0;
      const lat = ride.pickup.lat + (ride.dropoff.lat - ride.pickup.lat) * fraction;
      const lng = ride.pickup.lng + (ride.dropoff.lng - ride.pickup.lng) * fraction;
      sendCoords(lat, lng);
    }

    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(function (pos) {
        sendCoords(pos.coords.latitude, pos.coords.longitude);
      }, simulateAndSend, { timeout: 4000 });
    } else {
      simulateAndSend();
    }
  }

  function maybeBroadcastRiderLocation(ride) {
    const storedUser = getStoredUser();
    const isRider = storedUser && storedUser.user_type === 'rider';
    const inTrip = ride && ['assigned', 'arrived', 'in_progress'].indexOf(ride.status) !== -1 &&
      ride.rider && storedUser && ride.rider.id === storedUser.id;

    if (isRider && inTrip && !riderBroadcastIntervalId) {
      broadcastRiderLocation(ride);
      riderBroadcastIntervalId = setInterval(function () { broadcastRiderLocation(ride); }, 6000);
    } else if ((!isRider || !inTrip) && riderBroadcastIntervalId) {
      clearInterval(riderBroadcastIntervalId);
      riderBroadcastIntervalId = null;
    }
  }

  function updateRideStatus(ride) {
    currentRide = ride;
    if (rideStatusText) rideStatusText.textContent = ride && ride.status ? ride.status.replace('_', ' ') : 'No active ride';
    if (rideEtaText) rideEtaText.textContent = ride && ride.duration ? ride.duration + ' min' : '--';
    if (rideDriverText) rideDriverText.textContent = ride && ride.rider ? ride.rider.name : 'Waiting for match';
    if (rideFareText) rideFareText.textContent = ride && ride.estimated_fare ? 'KES ' + ride.estimated_fare : '--';

    if (rideTrackingText) {
      if (ride && ride.rider && ride.rider.current_lat && ride.rider.current_lng) {
        const target = ride.status === 'in_progress' ? ride.dropoff : ride.pickup;
        const distance = target ? haversineKm(ride.rider.current_lat, ride.rider.current_lng, target.lat, target.lng) : null;
        rideTrackingText.textContent = distance !== null
          ? ride.rider.name + ' is ' + distance.toFixed(1) + ' km from ' + (ride.status === 'in_progress' ? 'your dropoff' : 'your pickup') + ' (last updated just now)'
          : 'Waiting for rider location...';
      } else if (ride) {
        rideTrackingText.textContent = ride.status === 'searching' ? 'Looking for a nearby rider...' : 'Waiting for rider location...';
      } else {
        rideTrackingText.textContent = 'No ride to track yet.';
      }
    }

    manageTrackingPolling(ride);
    maybeBroadcastRiderLocation(ride);
  }

  function getCurrentRide() {
    const token = localStorage.getItem('uberboda_access_token');
    if (!token) return;
    fetch('/api/rides/current', {
      headers: { 'Authorization': 'Bearer ' + String(token).trim() }
    })
      .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
      .then(function (result) {
        if (!result.response.ok) return;
        const ride = result.payload.data && result.payload.data.ride ? result.payload.data.ride : null;
        updateRideStatus(ride);
        if (activeRidePanel) {
          activeRidePanel.innerHTML = ride ? '<strong>' + (ride.pickup ? ride.pickup.address : 'Ride') + '</strong><br>' + (ride.dropoff ? ride.dropoff.address : '') + '<br><small>Status: ' + (ride.status || 'unknown') + '</small>' : 'No active ride yet.';
        }
      })
      .catch(function () {});
  }

  function requestRide() {
    const token = localStorage.getItem('uberboda_access_token');
    const messageBox = document.getElementById('dashboardMessage');
    if (!token) {
      showMessage(messageBox, 'error', 'Please log in first to request a ride.');
      return;
    }
    if (!pickupLocation || !dropoffLocation) {
      showMessage(messageBox, 'error', 'Select both pickup and dropoff locations first.');
      return;
    }

    fetch('/api/rides/request', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + String(token).trim()
      },
      body: JSON.stringify({
        pickup_lat: pickupLocation.lat,
        pickup_lng: pickupLocation.lng,
        pickup_address: pickupAddressInput ? pickupAddressInput.value : 'Selected pickup',
        dropoff_lat: dropoffLocation.lat,
        dropoff_lng: dropoffLocation.lng,
        dropoff_address: dropoffAddressInput ? dropoffAddressInput.value : 'Selected dropoff',
        payment_method: paymentMethodSelect ? paymentMethodSelect.value : 'cash'
      })
    })
      .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
      .then(function (result) {
        if (!result.response.ok) {
          throw new Error(result.payload.error || 'Ride request failed.');
        }
        const ride = result.payload.data && result.payload.data.ride ? result.payload.data.ride : null;
        updateRideStatus(ride);
        showMessage(messageBox, 'success', 'Ride request submitted successfully.');
      })
      .catch(function (error) {
        showMessage(messageBox, 'error', error.message);
      });
  }

  function loadOpenRides() {
    const token = localStorage.getItem('uberboda_access_token');
    if (!token || !openRidesList) return;
    fetch('/api/rides/open', {
      headers: { 'Authorization': 'Bearer ' + String(token).trim() }
    })
      .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
      .then(function (result) {
        if (!result.response.ok) return;
        const rides = (result.payload.data && result.payload.data.rides) || [];
        if (!rides.length) {
          openRidesList.innerHTML = '<div class="alert alert-info mb-0">No open ride requests right now.</div>';
          return;
        }
        openRidesList.innerHTML = rides.map(function (ride) {
          return '<div class="border rounded p-3 mb-2"><strong>' + (ride.pickup && ride.pickup.address || 'Pickup') + '</strong> → <strong>' + (ride.dropoff && ride.dropoff.address || 'Dropoff') + '</strong><br><small>Fare estimate: KES ' + (ride.estimated_fare || '—') + '</small><br><button class="btn btn-warning btn-sm mt-2" data-action="accept-ride" data-ride-id="' + ride.id + '">Accept ride</button></div>';
        }).join('');
      });
  }

  function acceptRide(rideId) {
    const token = localStorage.getItem('uberboda_access_token');
    if (!token) return;
    fetch('/api/rides/' + rideId + '/accept', {
      method: 'PUT',
      headers: { 'Authorization': 'Bearer ' + String(token).trim() }
    })
      .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
      .then(function (result) {
        if (!result.response.ok) throw new Error(result.payload.error || 'Could not accept ride.');
        const ride = result.payload.data && result.payload.data.ride ? result.payload.data.ride : null;
        updateRideStatus(ride);
        if (activeRidePanel) activeRidePanel.innerHTML = '<strong>Accepted ride</strong><br>' + (ride && ride.pickup ? ride.pickup.address : '') + ' → ' + (ride && ride.dropoff ? ride.dropoff.address : '');
        loadOpenRides();
      })
      .catch(function (error) {
        if (activeRidePanel) activeRidePanel.innerHTML = error.message;
      });
  }

  function runRideAction(action, rideId) {
    const token = localStorage.getItem('uberboda_access_token');
    if (!token) return;
    const messageBox = document.getElementById('dashboardMessage');
    const endpoint = '/api/rides/' + (rideId || currentRide.id) + '/' + action;
    fetch(endpoint, {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + String(token).trim()
      },
      body: action === 'cancel' ? JSON.stringify({ reason: 'Cancelled from dashboard' }) : undefined
    })
      .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
      .then(function (result) {
        if (!result.response.ok) throw new Error(result.payload.error || 'Action failed.');
        if (messageBox) showMessage(messageBox, 'success', result.payload.data && result.payload.data.message ? result.payload.data.message : 'Ride updated.');
        getCurrentRide();
        loadOpenRides();
      })
      .catch(function (error) {
        if (messageBox) showMessage(messageBox, 'error', error.message);
      });
  }

  function payRide() {
    const token = localStorage.getItem('uberboda_access_token');
    if (!token || !currentRide) return;
    const messageBox = document.getElementById('dashboardMessage');
    const method = paymentMethodSelect ? paymentMethodSelect.value : 'cash';
    const endpoint = method === 'mpesa' ? '/api/payments/mpesa/stkpush' : '/api/payments/' + currentRide.id + '/cash';
    fetch(endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + String(token).trim()
      },
      body: method === 'mpesa' ? JSON.stringify({ ride_id: currentRide.id, phone: mpesaPhoneInput ? mpesaPhoneInput.value : '' }) : undefined
    })
      .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
      .then(function (result) {
        if (!result.response.ok) throw new Error(result.payload.error || 'Payment failed.');
        if (messageBox) showMessage(messageBox, 'success', result.payload.data && result.payload.data.message ? result.payload.data.message : 'Payment recorded.');
      })
      .catch(function (error) {
        if (messageBox) showMessage(messageBox, 'error', error.message);
      });
  }

  const loginForm = document.getElementById('login-form');
  const registerForm = document.getElementById('register-form');

  if (loginForm) {
    loginForm.addEventListener('submit', function (event) {
      event.preventDefault();
      const phone = document.getElementById('loginPhone').value.trim();
      const password = document.getElementById('loginPassword').value;

      fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone: phone, password: password })
      })
        .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
        .then(function (result) {
          if (!result.response.ok) {
            throw new Error(result.payload.error || 'Unable to sign you in.');
          }
          persistSession(result.payload.data || result.payload);
          showAuthMessage('success', '<strong>Welcome back!</strong> Signing you in to your dashboard...');
          setTimeout(function () { redirectAfterAuth((result.payload.data && result.payload.data.user) || null); }, 600);
        })
        .catch(function (error) {
          showAuthMessage('error', '<strong>Login failed.</strong> ' + error.message);
        });
    });
  }

  if (registerForm) {
    registerForm.addEventListener('submit', function (event) {
      event.preventDefault();
      const payload = {
        phone: document.getElementById('registerPhone').value.trim(),
        password: document.getElementById('registerPassword').value,
        first_name: document.getElementById('firstName').value.trim(),
        last_name: document.getElementById('lastName').value.trim(),
        email: document.getElementById('email').value.trim(),
        user_type: document.getElementById('userType').value
      };

      if (payload.user_type === 'rider') {
        payload.license_number = document.getElementById('licenseNumber').value.trim();
        payload.motorcycle_reg = document.getElementById('motorcycleReg').value.trim();
        payload.motorcycle_model = document.getElementById('motorcycleModel').value.trim();
        payload.motorcycle_color = document.getElementById('motorcycleColor').value.trim();
      }

      fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
        .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
        .then(function (result) {
          if (!result.response.ok) {
            throw new Error(result.payload.error || 'Registration could not be completed.');
          }
          showAuthMessage('success', '<strong>Account created!</strong> Preparing your dashboard...');
          return fetch('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ phone: payload.phone, password: payload.password })
          });
        })
        .then(function (response) { return response.json().then(function (payload) { return { response: response, payload: payload }; }); })
        .then(function (result) {
          if (!result.response.ok) {
            throw new Error(result.payload.error || 'Account created, but we could not sign you in automatically.');
          }
          persistSession(result.payload.data || result.payload);
          setTimeout(function () { redirectAfterAuth((result.payload.data && result.payload.data.user) || null); }, 600);
        })
        .catch(function (error) {
          showAuthMessage('error', '<strong>Registration failed.</strong> ' + error.message);
        });
    });
  }

  document.querySelectorAll('.action-btn').forEach(function (button) {
    button.addEventListener('click', function () {
      const messageBox = document.getElementById('dashboardMessage');
      if (button.dataset.action === 'request-ride') {
        requestRide();
        return;
      }

      if (button.dataset.action === 'pay-ride') {
        payRide();
        return;
      }

      if (button.dataset.action === 'cancel-ride') {
        runRideAction('cancel');
        return;
      }

      if (button.dataset.action === 'start-ride') {
        runRideAction('start');
        return;
      }

      if (button.dataset.action === 'arrive-ride') {
        runRideAction('arrive');
        return;
      }

      if (button.dataset.action === 'complete-ride') {
        runRideAction('complete');
        return;
      }

      if (messageBox) {
        messageBox.className = 'alert alert-success mt-3 mb-0';
        messageBox.innerText = button.dataset.message || 'Action completed.';
        messageBox.classList.remove('d-none');
      }
    });
  });

  if (setPickupBtn) {
    setPickupBtn.addEventListener('click', function () {
      setLocation('pickup', -1.286389, 36.817223, 'Nairobi CBD');
      activeLocationTarget = 'pickup';
    });
  }

  if (setDropoffBtn) {
    setDropoffBtn.addEventListener('click', function () {
      setLocation('dropoff', -1.267306, 36.813766, 'Westlands');
      activeLocationTarget = 'dropoff';
    });
  }

  if (pickupAddressInput) {
    pickupAddressInput.addEventListener('focus', function () {
      activeLocationTarget = 'pickup';
    });
    pickupAddressInput.addEventListener('change', function () {
      var value = pickupAddressInput.value.trim();
      if (value) {
        var coords = geocodeAddress(value);
        setLocation('pickup', coords.lat, coords.lng, value);
      }
    });
  }

  if (dropoffAddressInput) {
    dropoffAddressInput.addEventListener('focus', function () {
      activeLocationTarget = 'dropoff';
    });
    dropoffAddressInput.addEventListener('change', function () {
      var value = dropoffAddressInput.value.trim();
      if (value) {
        var coords = geocodeAddress(value);
        setLocation('dropoff', coords.lat, coords.lng, value);
      }
    });
  }

  if (requestRideBtn) {
    requestRideBtn.addEventListener('click', requestRide);
  }

  if (openRidesList) {
    loadOpenRides();
    openRidesList.addEventListener('click', function (event) {
      const button = event.target.closest('[data-action="accept-ride"]');
      if (button) {
        acceptRide(button.dataset.rideId);
      }
    });
  }

  const availabilityToggle = document.getElementById('availabilityToggle');
  if (availabilityToggle) {
    availabilityToggle.addEventListener('click', function () {
      const isOnline = availabilityToggle.textContent === 'Go online';
      availabilityToggle.textContent = isOnline ? 'Go offline' : 'Go online';
      availabilityToggle.classList.toggle('btn-light', !isOnline);
      availabilityToggle.classList.toggle('btn-dark', isOnline);
      availabilityToggle.style.color = isOnline ? 'white' : '#111827';
      const token = localStorage.getItem('uberboda_access_token');
      if (token) {
        fetch('/api/auth/riders/online', {
          method: 'PUT',
          headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + String(token).trim()
          },
          body: JSON.stringify({ is_available: isOnline, lat: -1.286389, lng: 36.817223 })
        }).catch(function () {});
      }
    });
  }

  populatePlacesDatalist();
  setMapHint();
  initializeMap();
  getCurrentRide();
});
