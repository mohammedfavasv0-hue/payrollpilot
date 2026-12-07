// Refresh the calculation while the settlement form is being filled in.
(function () {
  var form = document.getElementById("settlement-form");
  var result = document.getElementById("result");
  var timer;
  var latest = 0;

  function refresh() {
    var request = ++latest;
    fetch(form.dataset.preview, { method: "POST", body: new FormData(form) })
      .then(function (response) { return response.text(); })
      .then(function (html) {
        if (request === latest) { result.innerHTML = html; }  // ignore older replies
      });
  }

  form.addEventListener("input", function () {
    clearTimeout(timer);
    timer = setTimeout(refresh, 300);
  });
})();
