/**
 * Starts a headless Chrome with a profile of its own for the tests that need a real browser.
 */

const { spawn } = require('child_process')
const fs = require('fs')
const { tmpdir } = require('os')
const { join } = require('path')
const WebSocket = require('ws')

const { existsSync, mkdtempSync } = fs

const chromePaths = [
  process.env.CHROME_PATH,
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome',
  '/usr/bin/google-chrome-stable',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
  process.env.PROGRAMFILES && join(process.env.PROGRAMFILES, 'Google', 'Chrome', 'Application', 'chrome.exe'),
].filter(Boolean)

const chromePath = chromePaths.find((path) => existsSync(path))

const wait = (duration) => new Promise((resolve) => setTimeout(resolve, duration))
const removeDirectory = async (path) => {
  const remove = fs.rmSync || fs.rmdirSync
  for (const attempt of Array(50).keys()) {
    try {
      remove(path, { recursive: true, force: true })
      return
    } catch (error) {
      if (!['EBUSY', 'ENOTEMPTY', 'EPERM'].includes(error.code)) throw error
      await wait(100)
    }
  }
  throw new Error(`Could not remove temporary directory: ${path}`)
}
const withTimeout = (promise, duration, message) => new Promise((resolve, reject) => {
  const timeout = setTimeout(() => reject(new Error(message)), duration)
  promise.then(
    (value) => {
      clearTimeout(timeout)
      resolve(value)
    },
    (error) => {
      clearTimeout(timeout)
      reject(error)
    },
  )
})
const startProcess = (command, args, options) => {
  const childProcess = spawn(command, args, options)
  const started = new Promise((resolve, reject) => {
    childProcess.once('spawn', () => resolve(childProcess))
    childProcess.once('error', reject)
  })
  return { childProcess, started }
}

// Chrome picks a free DevTools port itself and prints the address once it listens, so nothing races for the port
// and nothing polls for Chrome to be ready. If Chrome exits first, its own output says why.
const waitForDevTools = (childProcess) => new Promise((resolve, reject) => {
  let output = ''
  childProcess.stderr.setEncoding('utf8')
  childProcess.stderr.on('data', (chunk) => {
    output += chunk
    const listening = output.match(/DevTools listening on (ws:\/\/\S+)/)
    if (listening) resolve(listening[1])
  })
  childProcess.once('exit', (code, signal) => {
    reject(new Error(`Chrome exited (${code ?? signal}) before DevTools was ready:\n${output.slice(-4000)}`))
  })
})

const openPage = async (browserUrl, url) => {
  const browser = await withTimeout(connect(browserUrl), 5000, 'Chrome DevTools connection timed out')
  try {
    const { targetId } = await browser.send('Target.createTarget', { url })
    return `ws://${new URL(browserUrl).host}/devtools/page/${targetId}`
  } finally {
    browser.close()
  }
}

const connect = (url) => new Promise((resolve, reject) => {
  const socket = new WebSocket(url)
  const pending = new Map()
  const state = { nextId: 0 }
  const rejectPending = (error) => {
    reject(error)
    for (const { reject: rejectRequest } of pending.values()) rejectRequest(error)
    pending.clear()
  }
  socket.on('error', rejectPending)
  socket.on('close', () => rejectPending(new Error('Chrome DevTools connection closed')))
  socket.on('message', (data) => {
    const message = JSON.parse(data)
    if (!message.id || !pending.has(message.id)) return
    const { resolve: resolveRequest, reject: rejectRequest } = pending.get(message.id)
    pending.delete(message.id)
    if (message.error) rejectRequest(new Error(message.error.message))
    else resolveRequest(message.result)
  })
  socket.on('open', () => resolve({
    close: () => socket.close(),
    send: (method, params = {}) => {
      const id = ++state.nextId
      const response = new Promise((resolveRequest, rejectRequest) => pending.set(id, { resolve: resolveRequest, reject: rejectRequest }))
      socket.send(JSON.stringify({ id, method, params }))
      return withTimeout(response, 10000, `Chrome DevTools command timed out: ${method}`).finally(() => pending.delete(id))
    },
  }))
})

const evaluate = async (client, expression) => {
  const { result, exceptionDetails } = await client.send('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
  })
  if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text)
  return result.value
}

const stopProcess = async (childProcess) => {
  if (childProcess.exitCode !== null || childProcess.signalCode !== null) return
  const exited = new Promise((resolve) => childProcess.once('exit', resolve))
  childProcess.kill('SIGTERM')
  try {
    await withTimeout(exited, 2000, 'Child process did not exit after SIGTERM')
  } catch {
    childProcess.kill('SIGKILL')
    await withTimeout(exited, 2000, 'Child process did not exit after SIGKILL')
  }
}

/**
 * Opens the url and calls the callback with a DevTools client for that page, then stops Chrome.
 */
const withChromePage = async (url, callback) => {
  const profile = mkdtempSync(join(tmpdir(), 'migaku-card-chrome-'))
  try {
    const chrome = startProcess(chromePath, [
      '--headless=new',
      '--no-sandbox',
      '--disable-dev-shm-usage',
      '--disable-gpu',
      '--no-first-run',
      '--no-default-browser-check',
      '--remote-debugging-port=0',
      `--user-data-dir=${profile}`,
    ], { stdio: ['ignore', 'ignore', 'pipe'] })
    try {
      await withTimeout(chrome.started, 5000, 'Chrome process did not start')
      const browserUrl = await withTimeout(waitForDevTools(chrome.childProcess), 60000, 'Chrome DevTools did not start')
      const pageUrl = await openPage(browserUrl, url)
      const client = await withTimeout(connect(pageUrl), 5000, 'Chrome DevTools connection timed out')
      try {
        await client.send('Runtime.enable')
        await callback(client)
      } finally {
        client.close()
      }
    } finally {
      await stopProcess(chrome.childProcess)
    }
  } finally {
    await removeDirectory(profile)
  }
}

module.exports = { chromePath, evaluate, startProcess, stopProcess, wait, withChromePage, withTimeout }
