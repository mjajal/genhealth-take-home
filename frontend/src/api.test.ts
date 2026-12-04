// FT1. Runs with Node's built-in test runner (`npm test`), no extra dependency.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ApiError, errorMessage, parseUtc } from './api.ts'

test('errorMessage handles all three detail shapes', () => {
  assert.equal(errorMessage('Order not found'), 'Order not found')
  assert.equal(errorMessage({ code: 'not_a_pdf', message: 'Upload a PDF file', retryable: false }), 'Upload a PDF file')
  assert.equal(errorMessage([{ loc: ['body', 'email'], msg: 'not a valid email address' }, { msg: 'too short' }]),
    'not a valid email address; too short')
  assert.equal(errorMessage(undefined), 'Request failed')
})

test('ApiError keeps field and retryable from the detail object', () => {
  const e = new ApiError(422, { code: 'invalid_npi', field: 'provider_npi', message: 'Not a valid NPI' })
  assert.equal(e.field, 'provider_npi')
  assert.equal(e.retryable, false)
  assert.equal(new ApiError(502, { code: 'extraction_failed', message: 'x', retryable: true }).retryable, true)
  assert.equal(new ApiError(404, 'Order not found').field, undefined)
})

test('parseUtc treats a zone-less timestamp as UTC', () => {
  assert.equal(parseUtc('2026-12-04T19:00:00').toISOString(), '2026-12-04T19:00:00.000Z')
  assert.equal(parseUtc('2026-12-04T19:00:00Z').toISOString(), '2026-12-04T19:00:00.000Z')
})
