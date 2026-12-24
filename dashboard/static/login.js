const form = document.getElementById("login"), key = document.getElementById("key"), message = document.getElementById("message");
async function connect(pin) {
  message.textContent = "Connecting…";
  try {
    const res = await fetch("/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin }) });
    const data = await res.json();
    if (!data.ok) { message.textContent = data.error + " Get a new one on the computer."; return; }
    sessionStorage.setItem("rose_token", data.token);
    localStorage.setItem("rose_device", data.device_token);
    location.replace("/");
  } catch { message.textContent = "Can't reach ROSE. Check that it is running."; }
}
form.addEventListener("submit", (e) => { e.preventDefault(); void connect(key.value); });
// A scanned code carries the key after the #, which browsers never send in the request.
const scanned = location.hash.slice(1);
if (scanned) { history.replaceState(null, "", "/login"); void connect(scanned); }
