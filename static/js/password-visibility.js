/* Add independent, keyboard-accessible visibility controls to auth password fields. */
document.querySelectorAll('.auth-card input[type="password"]').forEach(function (input) {
  var wrapper = document.createElement('div');
  wrapper.className = 'password-input';
  input.parentNode.insertBefore(wrapper, input);
  wrapper.appendChild(input);

  var button = document.createElement('button');
  button.type = 'button';
  button.className = 'password-toggle';
  button.setAttribute('aria-label', 'Show ' + (input.labels[0] ? input.labels[0].textContent.trim().toLowerCase() : 'password'));
  button.setAttribute('aria-pressed', 'false');
  if (input.id) button.setAttribute('aria-controls', input.id);
  button.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><path class="password-toggle-slash" d="M4 4l16 16"/></svg>';
  button.addEventListener('click', function () {
    var showing = input.type === 'password';
    input.type = showing ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(showing));
    button.setAttribute('aria-label', (showing ? 'Hide ' : 'Show ') + (input.labels[0] ? input.labels[0].textContent.trim().toLowerCase() : 'password'));
  });
  wrapper.appendChild(button);
});
