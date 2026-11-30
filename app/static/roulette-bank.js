const rouletteRows = document.querySelectorAll("[data-roulette-device]");

async function refreshRouletteBank() {
  try {
    const response = await fetch("/roulette/status", { cache: "no-store" });
    if (!response.ok) return;
    const accounts = await response.json();
    for (const row of rouletteRows) {
      const account = accounts[row.dataset.rouletteDevice];
      if (!account) continue;
      row.querySelector("[data-balance]").textContent = account.balance;
      row.querySelector("[data-reserved]").textContent = account.reserved;
      row.querySelector("[data-payout]").textContent = account.payout;
      row.querySelector("[data-reserved-note]").hidden = account.reserved === 0;
      row.querySelector("form").hidden = account.reserved !== 0;
    }
  } catch {
    // The next refresh can recover after a temporary disconnect.
  } finally {
    setTimeout(refreshRouletteBank, 2000);
  }
}

if (rouletteRows.length) setTimeout(refreshRouletteBank, 2000);
