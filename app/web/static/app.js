/* Vastu AI Studio — progressive enhancement (no framework required). */
(function () {
  "use strict";

  // Auto-dismiss alerts after 6s.
  document.querySelectorAll(".alert-success").forEach(function (el) {
    setTimeout(function () { el.style.display = "none"; }, 6000);
  });

  // Toggle button loading state on forms.
  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function () {
      var btn = form.querySelector('button[type="submit"]');
      if (btn && !btn.disabled) {
        btn.disabled = true;
        btn.dataset.label = btn.textContent;
        btn.textContent = "Please wait…";
      }
    });
  });
})();
