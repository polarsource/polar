export type CallbackOutcome = 'success' | 'denied' | 'invalid'

export type CallbackCopy = Record<
  CallbackOutcome,
  { title: string; message: string; note?: string }
>

export const loginCopy: CallbackCopy = {
  success: {
    title: 'You are signed in',
    message: 'Return to your terminal to continue.',
    note: 'You can close this tab.',
  },
  denied: {
    title: 'Sign-in canceled',
    message:
      'Authorization was denied. Return to your terminal and run <code>polar auth login</code> to try again.',
  },
  invalid: {
    title: 'Something went wrong',
    message:
      'This sign-in link is invalid or has expired. Return to your terminal and run <code>polar auth login</code> again.',
  },
}

export const autoCloseScript = `(() => {
  if (history.length > 1) return
  const note = document.getElementById("note")
  const fallback = note.textContent
  let seconds = 5
  const tick = () => {
    if (seconds === 0) {
      window.close()
      setTimeout(() => {
        note.textContent = fallback
      }, 300)
      return
    }
    note.innerHTML =
      "Closing this tab in <span class='seconds'>" + seconds + "</span>\u2026"
    seconds -= 1
    setTimeout(tick, 1000)
  }
  tick()
})()`

const autoClose = `<script>
${autoCloseScript}
</script>`

const logo = `<svg width="48" height="48" viewBox="-34 -34 378 378" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><path d="M137.95 113.838L58.12 34.007C49.22 41.134 41.134 49.22 34.007 58.12L113.838 137.95L0.941 137.95C-0.314 149.282 -0.314 160.718 0.941 172.05L113.838 172.05L34.007 251.88C41.134 260.78 49.22 268.866 58.12 275.993L137.95 196.162L137.95 309.059C149.282 310.314 160.718 310.314 172.05 309.059L172.05 0.941C160.718 -0.314 149.282 -0.314 137.95 0.941Z" fill="currentColor"/><path d="M259.878 40.87C238.754 60.282 223.431 85.176 215.617 112.78C207.802 140.384 207.802 169.616 215.617 197.22C223.431 224.824 238.754 249.718 259.878 269.13C268.277 261.412 275.798 252.791 282.305 243.423C266.084 228.298 254.337 209.003 248.348 187.649C242.359 166.295 242.359 143.705 248.348 122.351C254.337 100.997 266.084 81.702 282.305 66.577C275.798 57.209 268.277 48.588 259.878 40.87Z" fill="currentColor"/></svg>`

export const tokenCopy: CallbackCopy = {
  success: {
    title: 'Token received',
    message: 'Return to your terminal to continue.',
    note: 'You can close this tab.',
  },
  denied: {
    title: 'Token creation canceled',
    message:
      'No token was created. Return to your terminal and run <code>polar auth token</code> to try again.',
  },
  invalid: {
    title: 'Something went wrong',
    message:
      'This link is invalid or has expired. Return to your terminal and run <code>polar auth token</code> again.',
  },
}

export const callbackPage = (
  outcome: CallbackOutcome,
  copy: CallbackCopy = loginCopy,
) => {
  const { title, message, note } = copy[outcome]
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Polar CLI</title>
<style>
  :root {
    --background: #fff; --foreground: #000;
    --muted: rgba(0, 0, 0, 0.6); --code: rgba(0, 0, 0, 0.85);
    --code-background: rgba(0, 0, 0, 0.05); --code-border: rgba(0, 0, 0, 0.1);
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --background: #000; --foreground: #fff;
      --muted: rgba(255, 255, 255, 0.6); --code: rgba(255, 255, 255, 0.85);
      --code-background: rgba(255, 255, 255, 0.08); --code-border: rgba(255, 255, 255, 0.12);
    }
  }
  html, body { height: 100%; margin: 0; }
  body {
    display: flex; align-items: center; justify-content: center;
    background: var(--background); color: var(--foreground);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  main { display: flex; flex-direction: column; align-items: center; text-align: center; padding: 32px; max-width: 28rem; }
  svg {
    display: block; margin-bottom: 24px;
    animation: appear 600ms cubic-bezier(0.16, 1, 0.3, 1) both;
  }
  @keyframes appear {
    from { opacity: 0; transform: scale(0.9); }
    to { opacity: 1; transform: none; }
  }
  @media (prefers-reduced-motion: reduce) { svg { animation: none; } }
  h1 { font-size: 20px; font-weight: 500; margin: 0 0 12px; letter-spacing: -0.01em; }
  p { font-size: 15px; line-height: 1.6; margin: 0; color: var(--muted); }
  .seconds { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 14px; }
  code {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 13px; color: var(--code);
    background: var(--code-background); border: 1px solid var(--code-border);
    border-radius: 6px; padding: 1px 6px; white-space: nowrap;
  }
</style>
</head>
<body>
<main>
${logo}
<h1>${title}</h1>
<p>${message}${note ? ` <span id="note">${note}</span>` : ''}</p>
</main>
${outcome === 'success' ? autoClose : ''}
</body>
</html>
`
}
