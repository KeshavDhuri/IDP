/**
 * Utilities for extracting human-readable error messages from API / Axios errors.
 * Handles the backend's structured `{ success: false, error: { code, message } }`
 * envelope alongside FastAPI `detail`, flat `message`, plain strings, and Blobs.
 */

function firstNonEmptyString(...candidates) {
  for (const candidate of candidates) {
    if (typeof candidate === 'string') {
      const trimmed = candidate.trim();
      if (trimmed.length > 0) {
        return trimmed;
      }
    }
  }
  return null;
}

function extractDetailMessage(detail) {
  if (typeof detail === 'string') {
    return firstNonEmptyString(detail);
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === 'string') return item.trim();
        if (item && typeof item === 'object' && typeof item.msg === 'string') {
          return item.msg.trim();
        }
        return '';
      })
      .filter(Boolean);
    if (messages.length > 0) {
      return messages.join('; ');
    }
  }
  if (detail && typeof detail === 'object') {
    return firstNonEmptyString(detail.message, detail.msg);
  }
  return null;
}

/**
 * Extract a message string from a parsed response payload object or string.
 */
export function extractPayloadErrorMessage(data) {
  if (!data) return null;

  if (typeof data === 'string') {
    const trimmed = data.trim();
    if (!trimmed || trimmed.startsWith('<')) {
      return null;
    }
    return trimmed;
  }

  if (typeof data !== 'object') {
    return null;
  }

  const nested = firstNonEmptyString(data.error?.message, data.message);
  if (nested) {
    return nested;
  }

  return extractDetailMessage(data.detail);
}

/**
 * Synchronously extract a user-facing error message from an Axios/API or JS error.
 *
 * @param {unknown} err
 * @param {string} [fallback='An unexpected error occurred.']
 * @returns {string}
 */
export function extractApiErrorMessage(err, fallback = 'An unexpected error occurred.') {
  const safeFallback = firstNonEmptyString(fallback) || 'An unexpected error occurred.';

  if (!err) {
    return safeFallback;
  }

  if (typeof err === 'string') {
    return firstNonEmptyString(err) || safeFallback;
  }

  if (typeof err === 'object') {
    const responseData = err.response?.data;
    const payloadMessage = extractPayloadErrorMessage(responseData);
    if (payloadMessage) {
      return payloadMessage;
    }

    const directMessage = firstNonEmptyString(err.message);
    if (directMessage) {
      return directMessage;
    }
  }

  return safeFallback;
}

/**
 * Async variant that also decodes JSON/text error payloads returned as Blobs
 * (for endpoints configured with `responseType: 'blob'`).
 *
 * @param {unknown} err
 * @param {string} [fallback='An unexpected error occurred.']
 * @returns {Promise<string>}
 */
export async function extractApiErrorMessageAsync(err, fallback = 'An unexpected error occurred.') {
  const data = err?.response?.data;
  if (typeof Blob !== 'undefined' && data instanceof Blob) {
    try {
      const text = await data.text();
      if (text && text.trim()) {
        try {
          const parsed = JSON.parse(text);
          const payloadMsg = extractPayloadErrorMessage(parsed);
          if (payloadMsg) {
            return payloadMsg;
          }
        } catch {
          const textMsg = extractPayloadErrorMessage(text);
          if (textMsg) {
            return textMsg;
          }
        }
      }
    } catch {
      // Fall through to synchronous extraction
    }
  }

  return extractApiErrorMessage(err, fallback);
}
