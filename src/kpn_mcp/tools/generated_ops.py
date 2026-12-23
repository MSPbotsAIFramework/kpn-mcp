"""Generated from the vendor OpenAPI spec by t725 gen_tools.py. Do not edit by hand."""
SPEC_VERSION = '1.0'
OPS = [{'name': 'kpn_get_disturbance_check_by_address',
  'method': 'GET',
  'path': '/network/kpn/disturbance-check/address',
  'cls': 'read',
  'summary': 'Get the internet connection and technology information of a Dutch address, identified by postcode, house number and '
             'optional house number extension. Read-only; the result is a single record, there is no paging.',
  'params': [{'py': 'zip_code',
              'wire': 'zip_code',
              'loc': 'query',
              'req': True,
              'type': 'string',
              'item': None,
              'enum': None,
              'csv': False,
              'desc': 'Zip code of the address'},
             {'py': 'house_number',
              'wire': 'house_number',
              'loc': 'query',
              'req': True,
              'type': 'string',
              'item': None,
              'enum': None,
              'csv': False,
              'desc': 'House number of the address'},
             {'py': 'api_version',
              'wire': 'api-version',
              'loc': 'query',
              'req': False,
              'type': 'string',
              'item': None,
              'enum': None,
              'csv': False,
              'desc': 'API Version. If no version is provided it defaults to latest version.'},
             {'py': 'house_number_extension',
              'wire': 'house_number_extension',
              'loc': 'query',
              'req': False,
              'type': 'string',
              'item': None,
              'enum': None,
              'csv': False,
              'desc': 'House number extension of the address'}],
  'body': None,
  'oid': ''}]

# Response keys never returned, at any depth (lower-case match; separators may be _, - or space, or absent for camelCase).
_S = r"[_\- ]?"
DROP_PATTERN = (
    r"cost(?!" + _S + r"cent(er|re))|price|pricing|margin|revenue|budget|custom" + _S + r"(field|attribute|propert)"
    r"|(^|[_\- ])(url|uri)([_\- ]|$)|url$|uri$|external" + _S + r"link|links?$|^links?[_\- ]|href|published" + _S + r"id|report" + _S + r"access"
    r"|token|secret|passw|api" + _S + r"key|access" + _S + r"key|private" + _S + r"key"
    r"|request" + _S + r"body|automation" + _S + r"params|uri" + _S + r"params|(^|[_\- ])(command|script|trace|logs?)([_\- ]|$)|connection" + _S + r"string"
    r"|e" + _S + r"mail(?!" + _S + r"count)|phone|mobile" + _S + r"(number|no|nr|phone)|user" + _S + r"name|(^|[_\- ])login"
)
UNTESTED = True  # no live KPN account has called the generated tool yet
