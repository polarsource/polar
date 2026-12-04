import type {
  Answer,
  Constant,
  Generator,
  Section,
} from '@/services/billing-config/generate/contract'

const WIDTH = 88

const RESERVED = new Set(
  'False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield typing mro str int bool dict'.split(
    ' ',
  ),
)

const attribute = ({ name, value }: Constant) => {
  const literal = JSON.stringify(value)
  return `    ${name}: typing.Literal[${literal}] = ${literal}`
}

const union = ({ type, constants, open }: Section) => {
  if (open) return `${type} = str`
  if (constants.length === 0) return `${type} = typing.Never`
  const values = constants.map(({ value }) => JSON.stringify(value))
  const line = `${type} = typing.Literal[${values.join(', ')}]`
  return line.length <= WIDTH
    ? line
    : [
        `${type} = typing.Literal[`,
        ...values.map((value) => `    ${value},`),
        ']',
      ].join('\n')
}

const section = (section: Section) =>
  [
    `class ${section.group}:`,
    `    """${section.description}"""`,
    ...(section.constants.length === 0 ? [] : ['']),
    ...section.constants.map(attribute),
    '',
    '',
    union(section),
  ].join('\n')

const ANSWER_TYPES: Record<string, string> = {
  text: 'str',
  number: 'int',
  date: 'str',
  checkbox: 'bool',
}

const answerType = ({ type, options }: Answer) =>
  type === 'select' && options.length > 0
    ? `typing.Literal[${options.map((option) => JSON.stringify(option)).join(', ')}]`
    : (ANSWER_TYPES[type] ?? 'str | int | bool')

const ANSWERS = 'dict[str, str | int | bool | None]'

const answersFunction = (answers: ReadonlyArray<Answer>) =>
  [
    'def custom_field_data(',
    '    *,',
    ...answers.map(
      (answer) => `    ${answer.name}: ${answerType(answer)} | None = None,`,
    ),
    `) -> ${ANSWERS}:`,
    '    """The answers to the custom fields in the config, keyed by slug."""',
    `    _answers: ${ANSWERS} = {`,
    ...answers.map(
      ({ name, slug }) => `        ${JSON.stringify(slug)}: ${name},`,
    ),
    '    }',
    '    return {',
    '        _slug: _answer for _slug, _answer in _answers.items() if _answer is not None',
    '    }',
  ].join('\n')

export const python: Generator = {
  title: 'Python',
  file: 'polar_types.py',
  manifests: ['pyproject.toml', 'requirements.txt', 'setup.py', 'Pipfile'],
  comment: '#',
  directives: ['fmt: off', 'ruff: noqa', 'flake8: noqa', 'pylint: skip-file'],
  reserved: RESERVED,
  render: (sections, answers) =>
    [
      'import typing',
      ...sections.map(section),
      ...(answers.length === 0 ? [] : [answersFunction(answers)]),
    ].join('\n\n\n'),
}
