(() => {
  const analyzeBtn = document.getElementById('analyze-btn');
  const cityInput = document.getElementById('city-input');
  const resultsWrap = document.getElementById('analysis-results');
  const emptyState = document.getElementById('analysis-empty');
  const rawJson = document.getElementById('raw-json');

  let priceChart = null;
  let pieChart = null;

  function showLoading(yes) {
    if (yes) {
      analyzeBtn.disabled = true;
      analyzeBtn.textContent = 'Analyzing…';
    } else {
      analyzeBtn.disabled = false;
      analyzeBtn.textContent = 'Analyze';
    }
  }

  function showResults(data) {
    emptyState.style.display = 'none';
    resultsWrap.style.display = 'block';

    // Populate weather stats
    const weatherStats = document.getElementById('weather-stats');
    weatherStats.innerHTML = '';

    const createStat = (label, value) => {
      const div = document.createElement('div');
      div.className = 'stat';
      div.innerHTML = `<div style="font-weight:700; color:#2f8a36">${value}</div><div style="font-size:12px; color:#666">${label}</div>`;
      return div;
    };

    const w = data.weather || {};
    weatherStats.appendChild(createStat('Temperature', `${w.temperature ?? '-'}°C`));
    weatherStats.appendChild(createStat('Humidity', `${w.humidity ?? '-'}%`));
    weatherStats.appendChild(createStat('Precipitation', `${w.precipitation ?? '-'} mm`));

    // Prices bar chart
    const prices = data.prices || {};
    const labels = Object.keys(prices);
    const values = labels.map(l => prices[l]);

    const ctx = document.getElementById('prices-bar').getContext('2d');
    if (priceChart) priceChart.destroy();
    priceChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [{
          label: 'Price (local units)',
          data: values,
          backgroundColor: labels.map((_,i) => `rgba(44,140,52,${0.5 + (i*0.08)})`),
          borderColor: labels.map((_,i) => `rgba(44,140,52,${0.9 - (i*0.05)})`),
          borderWidth: 1
        }]
      },
      options: {
        maintainAspectRatio: false,
        responsive: true,
        scales: { y: { beginAtZero: true } },
      }
    });

    // Crop pie chart — derive counts / weights
    const recs = data.recommendations || [];
    // produce dataset where each crop has equal weight by default
    const pieLabels = recs;
    const pieValues = recs.map(() => 1);

    const ctx2 = document.getElementById('crop-pie').getContext('2d');
    if (pieChart) pieChart.destroy();
    pieChart = new Chart(ctx2, {
      type: 'pie',
      data: {
        labels: pieLabels,
        datasets: [{
          data: pieValues,
          backgroundColor: pieLabels.map((_,i) => `hsl(${i * 60 % 360}deg 60% 55% / 0.9)`),
          borderColor: '#fff',
          borderWidth: 2
        }]
      },
      options: {
        plugins: { legend: { position: 'bottom' } },
        maintainAspectRatio: false,
      }
    });

    rawJson.textContent = JSON.stringify(data, null, 2);
  }

  async function fetchAnalysis(city) {
    let url = `/analysis/api/?city=${encodeURIComponent(city)}`;
    const res = await fetch(url, { method: 'GET' });
    if (!res.ok) {
      throw new Error(`Server returned ${res.status}`);
    }
    return await res.json();
  }

  analyzeBtn.addEventListener('click', async () => {
    const city = cityInput.value && cityInput.value.trim();
    if (!city) {
      cityInput.focus();
      cityInput.style.border = '1px solid #d44';
      setTimeout(() => cityInput.style.border = '', 1200);
      return;
    }

    try {
      showLoading(true);
      const data = await fetchAnalysis(city);
      showResults(data);
    } catch (err) {
      console.error(err);
      alert('Failed to fetch analysis: ' + err.message);
    } finally {
      showLoading(false);
    }
  });

})();
