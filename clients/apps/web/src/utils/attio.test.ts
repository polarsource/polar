import { afterEach, describe, expect, it, vi } from 'vitest'
import { createPerson, normalizeLinkedinUrl, upsertCompany } from './attio'

describe('normalizeLinkedinUrl', () => {
  it.each([
    ['https://linkedin.com/in/janedoe', 'https://www.linkedin.com/in/janedoe'],
    [
      'https://www.linkedin.com/in/janedoe/?utm=1',
      'https://www.linkedin.com/in/janedoe',
    ],
    ['linkedin.com/in/janedoe', 'https://www.linkedin.com/in/janedoe'],
    [
      '  http://fr.linkedin.com/in/jane-doe  ',
      'https://www.linkedin.com/in/jane-doe',
    ],
  ])('normalizes %s', (input, expected) => {
    expect(normalizeLinkedinUrl(input)).toBe(expected)
  })

  it.each([
    '',
    undefined,
    'janedoe',
    'https://example.com/in/janedoe',
    'Jane Doe',
  ])('returns null for %s', (input) => {
    expect(normalizeLinkedinUrl(input)).toBeNull()
  })
})

describe('createPerson', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
  })

  const input = {
    firstName: 'Jane',
    lastName: 'Doe',
    email: 'jane@example.com',
    linkedinUrl: 'https://linkedin.com/in/janedoe',
  }

  const record = { data: { id: { record_id: 'rec_1' } } }

  it('retries without linkedin when Attio rejects the handle', async () => {
    vi.stubEnv('ATTIO_API_KEY', 'key')
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            validation_errors: [{ message: 'LINKEDIN_HANDLE_INVALID' }],
          }),
          { status: 400 },
        ),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify(record)))
    vi.stubGlobal('fetch', fetchMock)

    const person = await createPerson(input)

    expect(person.id.record_id).toBe('rec_1')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    const first = JSON.parse(fetchMock.mock.calls[0][1].body)
    const second = JSON.parse(fetchMock.mock.calls[1][1].body)
    expect(first.data.values.linkedin).toBe(
      'https://www.linkedin.com/in/janedoe',
    )
    expect(second.data.values.linkedin).toBeUndefined()
  })

  it('does not retry on other errors', async () => {
    vi.stubEnv('ATTIO_API_KEY', 'key')
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({}), { status: 500 }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(createPerson(input)).rejects.toThrow('Attio API error 500')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})

describe('upsertCompany', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
  })

  const record = { data: { id: { record_id: 'rec_1' } } }

  const invalidDomainResponse = () =>
    new Response(
      JSON.stringify({
        status_code: 400,
        type: 'invalid_request_error',
        code: 'validation_type',
        message:
          'An invalid value was passed to attribute with slug "domains".',
        validation_errors: [
          {
            code: 'invalid',
            path: ['domain'],
            message: 'Invalid Domain. Please check the domain suffix is valid.',
          },
        ],
      }),
      { status: 400 },
    )

  const attioMock = () =>
    vi.fn(async (_url: string, init: RequestInit) => {
      const body = JSON.parse(init.body as string)
      return body.data.values.domains
        ? invalidDomainResponse()
        : new Response(JSON.stringify(record))
    })

  it('upserts by domain for a valid website', async () => {
    vi.stubEnv('ATTIO_API_KEY', 'key')
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(record)))
    vi.stubGlobal('fetch', fetchMock)

    await upsertCompany({ name: 'Acme', website: 'https://www.acme.com/about' })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toContain('matching_attribute=domains')
    expect(init.method).toBe('PUT')
    expect(JSON.parse(init.body).data.values.domains).toEqual([
      { domain: 'acme.com' },
    ])
  })

  it.each(['localhost', 'acme', 'http://127.0.0.1:3000', 'acme.c0m'])(
    'does not send an invalid domain for %s',
    async (website) => {
      vi.stubEnv('ATTIO_API_KEY', 'key')
      const fetchMock = attioMock()
      vi.stubGlobal('fetch', fetchMock)

      const company = await upsertCompany({ name: 'Acme', website })

      expect(company.id.record_id).toBe('rec_1')
      expect(fetchMock).toHaveBeenCalledTimes(1)
    },
  )

  it('creates the company without a domain when Attio rejects it', async () => {
    vi.stubEnv('ATTIO_API_KEY', 'key')
    const fetchMock = attioMock()
    vi.stubGlobal('fetch', fetchMock)

    const company = await upsertCompany({
      name: 'Acme',
      website: 'https://acme.invalidtld',
    })

    expect(company.id.record_id).toBe('rec_1')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    const [retryUrl, retryInit] = fetchMock.mock.calls[1]
    expect(retryUrl).not.toContain('matching_attribute')
    expect(retryInit.method).toBe('POST')
    expect(JSON.parse(retryInit.body as string).data.values).toEqual({
      name: 'Acme',
    })
  })

  it('does not retry on other errors', async () => {
    vi.stubEnv('ATTIO_API_KEY', 'key')
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({}), { status: 500 }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(
      upsertCompany({ name: 'Acme', website: 'acme.com' }),
    ).rejects.toThrow('Attio API error 500')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
