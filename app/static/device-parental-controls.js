const lockForm = document.getElementById("device-lock-form");
const manualLock = lockForm.elements.namedItem("manual_lock");
const lockStatus = document.getElementById("device-lock-status");

manualLock.addEventListener("change", async () => {
    const checked = manualLock.checked;
    const body = new FormData(lockForm);
    manualLock.disabled = true;
    lockStatus.textContent = "Sofortsperre wird gespeichert …";
    try {
        const response = await fetch(lockForm.action, {
            method: "POST",
            headers: { Accept: "application/json" },
            body,
        });
        if (!response.ok) throw new Error(response.statusText);
        const saved = await response.json();
        manualLock.checked = saved.manualLock;
        lockStatus.textContent = saved.manualLock ? "Sofortsperre aktiviert." : "Sofortsperre aufgehoben.";
    } catch {
        manualLock.checked = !checked;
        lockStatus.textContent = "Speichern konnte nicht bestätigt werden. Bitte erneut versuchen.";
    } finally {
        manualLock.disabled = false;
    }
});
