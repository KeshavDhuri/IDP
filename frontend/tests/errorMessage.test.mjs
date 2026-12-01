import { describe, it } from 'node:test';
import assert from 'node:assert/strict';

import {
  extractApiErrorMessage,
  extractApiErrorMessageAsync,
  extractPayloadErrorMessage,
} from '../src/utils/errorMessage.js';

describe('extractApiErrorMessage', () => {
  it('extracts nested backend error.message from Axios 400/401 envelopes', () => {
    const axios400 = {
      message: 'Request failed with status code 400',
      response: {
        status: 400,
        data: {
          success: false,
          error: {
            code: 'INVALID_FILE',
            message:
              "File content does not match the expected format for 'image/png'. File signature mismatch.",
            details: null,
            request_id: 'req-123',
          },
        },
      },
    };

    assert.equal(
      extractApiErrorMessage(axios400, 'Failed to upload document.'),
      "File content does not match the expected format for 'image/png'. File signature mismatch."
    );

    const axios401 = {
      message: 'Request failed with status code 401',
      response: {
        status: 401,
        data: {
          success: false,
          error: {
            code: 'UNAUTHORIZED',
            message: 'Incorrect email or password.',
          },
        },
      },
    };

    assert.equal(
      extractApiErrorMessage(axios401, 'Authentication failed.'),
      'Incorrect email or password.'
    );
  });

  it('prefers nested error.message over flat message and generic Axios status text', () => {
    const err = {
      message: 'Request failed with status code 422',
      response: {
        data: {
          error: { message: 'Specific nested error message.' },
          message: 'Outer summary',
        },
      },
    };

    assert.equal(
      extractApiErrorMessage(err, 'Fallback'),
      'Specific nested error message.'
    );
  });

  it('supports flat message, FastAPI string detail, and Pydantic detail arrays', () => {
    assert.equal(
      extractApiErrorMessage(
        { response: { data: { message: 'Legacy message' } }, message: 'Axios err' },
        'Fallback'
      ),
      'Legacy message'
    );

    assert.equal(
      extractApiErrorMessage(
        { response: { data: { detail: 'FastAPI detail error' } }, message: 'Axios err' },
        'Fallback'
      ),
      'FastAPI detail error'
    );

    assert.equal(
      extractApiErrorMessage(
        {
          response: {
            data: {
              detail: [
                { loc: ['body', 'email'], msg: 'value is not a valid email address' },
                { loc: ['body', 'password'], msg: 'field required' },
              ],
            },
          },
          message: 'Request failed with status code 422',
        },
        'Fallback'
      ),
      'value is not a valid email address; field required'
    );
  });

  it('ignores raw HTML string bodies and falls back cleanly', () => {
    const htmlErr = {
      message: 'Request failed with status code 502',
      response: {
        data: '<!DOCTYPE html><html><body>Bad Gateway</body></html>',
      },
    };

    assert.equal(
      extractApiErrorMessage(htmlErr, 'Upload failed.'),
      'Request failed with status code 502'
    );
  });

  it('preserves direct JS Error messages and handles null/empty error inputs', () => {
    assert.equal(
      extractApiErrorMessage(new Error('Full name is required.'), 'Authentication failed.'),
      'Full name is required.'
    );

    assert.equal(extractApiErrorMessage(null, 'Default fallback.'), 'Default fallback.');
    assert.equal(extractApiErrorMessage({}, 'Default fallback.'), 'Default fallback.');
    assert.equal(
      extractApiErrorMessage({ response: { data: { error: { message: '   ' } } } }, 'Default fallback.'),
      'Default fallback.'
    );
  });
});

describe('extractApiErrorMessageAsync', () => {
  it('unwraps nested error.message from JSON Blob error payloads', async () => {
    const blob = new Blob(
      [
        JSON.stringify({
          success: false,
          error: { code: 'NOT_FOUND', message: 'Preview file missing on storage.' },
        }),
      ],
      { type: 'application/json' }
    );

    const msg = await extractApiErrorMessageAsync(
      { response: { data: blob }, message: 'Request failed with status code 404' },
      'Failed to load preview.'
    );

    assert.equal(msg, 'Preview file missing on storage.');
  });

  it('handles plain text Blob payloads and falls back safely for non-Blob errors', async () => {
    const textBlob = new Blob(['Plain error detail'], { type: 'text/plain' });
    assert.equal(
      await extractApiErrorMessageAsync({ response: { data: textBlob } }, 'Fallback'),
      'Plain error detail'
    );

    assert.equal(
      await extractApiErrorMessageAsync(
        { response: { data: { error: { message: 'Nested JSON' } } } },
        'Fallback'
      ),
      'Nested JSON'
    );

    assert.equal(extractPayloadErrorMessage('Direct payload error'), 'Direct payload error');
  });
});
