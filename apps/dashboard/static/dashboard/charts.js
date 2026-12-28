"use strict";

document.getElementById("station").addEventListener("change", (event) => {
  // Keep the chosen period when another station is selected.
  location.href = event.target.value + location.search;
});

const source = document.getElementById("series");
if (source) {
  const { labels, values, available, step } = JSON.parse(source.textContent);
  const INK = "#12283c", SLATE = "#506478", LINE = "#d5dfe7";
  const BLUE = "#257de0", ORANGE = "#f47230", AQUA = "#00b894";
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

  Object.assign(Chart.defaults, { color: SLATE, maintainAspectRatio: false });
  if (reduced) Chart.defaults.animation = false;
  else Chart.defaults.animation.duration = 250;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.font.size = 14;

  // A vertical line at the position the tooltip describes.
  const crosshair = {
    id: "crosshair",
    afterDatasetsDraw({ ctx, chartArea, tooltip }) {
      if (!tooltip || !tooltip.getActiveElements().length) return;
      ctx.save();
      ctx.strokeStyle = SLATE;
      ctx.beginPath();
      ctx.moveTo(tooltip.caretX, chartArea.top);
      ctx.lineTo(tooltip.caretX, chartArea.bottom);
      ctx.stroke();
      ctx.restore();
    },
  };

  const line = (label, data, color) => ({
    label, data, borderColor: color, backgroundColor: color, borderWidth: 2,
    // A value between two gaps has no line, so it needs a point to be visible.
    pointRadius: (context) => {
      const { dataIndex: index, dataset } = context;
      const alone = dataset.data[index - 1] == null && dataset.data[index + 1] == null;
      return dataset.data[index] != null && alone ? 3 : 0;
    },
    pointHoverRadius: 5, pointHoverBorderColor: "#fff", pointHoverBorderWidth: 2,
  });

  const options = (unit, { legend = true, y = {} } = {}) => ({
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { display: legend, align: "start", labels: { usePointStyle: true, pointStyle: "line", color: INK } },
      tooltip: {
        backgroundColor: "#fff", titleColor: SLATE, bodyColor: INK, borderColor: LINE,
        borderWidth: 1, padding: 10, usePointStyle: true,
        callbacks: { label: (item) => ` ${item.formattedValue} ${unit}  ${item.dataset.label}` },
      },
    },
    scales: {
      x: { grid: { display: false }, border: { color: SLATE }, ticks: { maxRotation: 0, autoSkipPadding: 24 } },
      y: { grid: { color: LINE }, border: { display: false }, ...y },
    },
  });

  new Chart("temperature", {
    type: "line",
    data: {
      labels,
      datasets: [
        line("Maximum", values.temperature_max, ORANGE),
        line("Mean", values.temperature_mean, BLUE),
        line("Minimum", values.temperature_min, AQUA),
      ],
    },
    options: options("°C"),
    plugins: [crosshair],
  });
  new Chart("precipitation", {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: `per ${step}`, data: values.precipitation, backgroundColor: BLUE, hoverBackgroundColor: "#0e3d7e",
        maxBarThickness: 24, categoryPercentage: 1, barPercentage: 0.8,
        borderRadius: labels.length < 150 ? 4 : 0,
      }],
    },
    options: options("mm", { legend: false, y: { beginAtZero: true } }),
  });
  new Chart("available", {
    type: "line",
    data: {
      labels,
      datasets: [
        line("Mean temperature", available.temperature_mean, BLUE),
        line("Precipitation", available.precipitation, ORANGE),
      ],
    },
    options: options("%", { y: { min: 0, max: 100, ticks: { stepSize: 25 } } }),
    plugins: [crosshair],
  });
}
