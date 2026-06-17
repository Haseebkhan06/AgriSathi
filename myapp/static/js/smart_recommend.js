(function () {
  const photoInput = document.getElementById('smart-photo');
  const cityInput = document.getElementById('smart-city');
  const analyzeBtn = document.getElementById('smart-analyze');
  const resultBox = document.getElementById('smart-result');
  const preview = document.getElementById('smart-preview');
  const cityLabel = document.getElementById('smart-city-label');
  const summary = document.getElementById('smart-summary');
  const picks = document.getElementById('smart-picks');

  function setLoading(loading) {
    analyzeBtn.disabled = loading;
    analyzeBtn.textContent = loading ? 'Analyzing…' : 'Smart analyze';
  }

  function showError(msg) {
    resultBox.style.display = 'block';
    cityLabel.textContent = 'Error';
    summary.textContent = msg;
    picks.textContent = '—';
  }

  async function uploadAndAnalyze(fd) {
    setLoading(true);
    try {
      const res = await fetch('/recommend-crop/api/smart/', { method: 'POST', body: fd });
      if (!res.ok) throw new Error('Server returned ' + res.status);
      const data = await res.json();

      // update UI
      resultBox.style.display = 'block';
      cityLabel.textContent = data.city || 'Unknown';
      summary.textContent = data.explanation || 'Recommendations ready';
      const rec = (data.recommendations || []).slice(0,3).join(', ') || 'No suggestions';
      picks.textContent = rec;

      // preview: prefer server thumbnail when available
      if (data.image_preview) {
        preview.innerHTML = `<img src="${data.image_preview}" style="width:100%; height:100%; object-fit:cover; display:block;" />`;
      } else if (photoInput.files && photoInput.files[0]) {
        const f = photoInput.files[0];
        const r = new FileReader();
        r.onload = () => preview.innerHTML = `<img src="${r.result}" style="width:100%; height:100%; object-fit:cover; display:block;" />`;
        r.readAsDataURL(f);
      } else {
        preview.innerHTML = '<div style="padding:8px;color:#666">No image</div>';
      }

    } catch (err) {
      console.error(err);
      showError('Failed to analyze — ' + (err.message || 'unknown'));
    } finally { setLoading(false); }
  }

  analyzeBtn.addEventListener('click', () => {
    // gather city field — fallback to main dashboard input if present
    const city = cityInput.value && cityInput.value.trim();
    const fd = new FormData();
    if (photoInput.files && photoInput.files[0]) fd.append('photo', photoInput.files[0]);
    if (city) {
      fd.append('city', city);
      uploadAndAnalyze(fd);
      return;
    }

    // if no city, ask for geolocation
    if (navigator.geolocation) {
      analyzeBtn.disabled = true;
      navigator.geolocation.getCurrentPosition((pos) => {
        fd.append('lat', pos.coords.latitude);
        fd.append('lon', pos.coords.longitude);
        uploadAndAnalyze(fd);
      }, (err) => {
        analyzeBtn.disabled = false;
        showError('Please enter a city or allow location access.');
      });
    } else {
      showError('Please enter a city name.');
    }
  });

})();
