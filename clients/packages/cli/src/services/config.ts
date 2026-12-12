import { homedir } from 'node:os'
import { Context, Effect, FileSystem, Layer, Path, Schema } from 'effect'
import { AuthError, OrganizationSelection } from '@/schemas/Auth'

const ConfigFile = Schema.Struct({
  activeOrganization: Schema.optional(OrganizationSelection),
})

const sameSelection = (
  a: OrganizationSelection | undefined,
  b: OrganizationSelection | undefined,
) => a?.id === b?.id && a?.environment === b?.environment

export class CLIConfig extends Context.Service<
  CLIConfig,
  {
    getActiveOrganization: Effect.Effect<
      OrganizationSelection | undefined,
      AuthError
    >
    setActiveOrganization: (
      selection: OrganizationSelection | undefined,
    ) => Effect.Effect<void, AuthError>
  }
>()('CLIConfig') {
  static readonly make = Effect.gen(function* () {
    const fs = yield* FileSystem.FileSystem
    const path = yield* Path.Path
    const directory = path.join(
      process.platform === 'win32'
        ? process.env['APPDATA'] || path.join(homedir(), 'AppData', 'Roaming')
        : process.env['XDG_CONFIG_HOME'] || path.join(homedir(), '.config'),
      'polar-cli',
    )
    const file = path.join(directory, 'config.json')
    const read = Effect.gen(function* () {
      const content = yield* fs.readFileString(file).pipe(
        Effect.catchReason(
          'PlatformError',
          'NotFound',
          () => Effect.void,
          () =>
            Effect.fail(
              new AuthError({
                message: `Unable to read ${file}. Check its permissions.`,
              }),
            ),
        ),
      )
      if (content === undefined) return undefined
      return yield* Schema.decodeEffect(Schema.fromJsonString(ConfigFile))(
        content,
      ).pipe(
        Effect.mapError(
          (error) =>
            new AuthError({
              message: `Invalid config in ${file}. Fix or remove the file and select your organization again.`,
              cause: error,
            }),
        ),
      )
    })
    return CLIConfig.of({
      getActiveOrganization: read.pipe(
        Effect.map((config) => config?.activeOrganization),
        Effect.withSpan('CLIConfig.getActiveOrganization'),
      ),
      setActiveOrganization: Effect.fn('CLIConfig.setActiveOrganization')(
        function* (selection: OrganizationSelection | undefined) {
          const config = yield* read
          if (
            config?.activeOrganization !== undefined &&
            sameSelection(config.activeOrganization, selection)
          )
            return
          if (config === undefined && selection === undefined) return
          yield* fs.makeDirectory(directory, { recursive: true })
          yield* fs.writeFileString(
            file,
            `${JSON.stringify({ activeOrganization: selection }, null, 2)}\n`,
          )
        },
        Effect.mapError((error) =>
          error instanceof AuthError
            ? error
            : new AuthError({
                message: `Unable to write ${file}. Check its permissions.`,
              }),
        ),
      ),
    })
  })

  static readonly layer = Layer.effect(this, this.make)
}
