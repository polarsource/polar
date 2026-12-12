//! Typed settings for Polar services.

use std::collections::HashMap;

use serde::de::DeserializeOwned;

#[derive(Debug, thiserror::Error)]
pub enum SettingsError {
    #[error("failed to read .env")]
    Dotenv(#[from] dotenvy::Error),
    #[error("failed to deserialize settings")]
    Deserialize(#[from] envy::Error),
}

const PREFIX: &str = "POLAR_";

/// Loads typed settings from the process environment and an optional `.env` file.
///
/// The file is searched for in the working directory and its parents. Environment
/// variables take precedence over file entries with the same name.
/// Only keys starting with `POLAR_` are read, and the
/// prefix is removed before deserialization.
///
/// # Errors
/// Returns an error if the file is unreadable or malformed, or if the settings
/// cannot be deserialized.
pub fn load_settings<T: DeserializeOwned>() -> Result<T, SettingsError> {
    let mut values: HashMap<_, _> = std::env::vars().collect();
    match dotenvy::dotenv_iter() {
        Ok(entries) => {
            for entry in entries {
                let (key, value) = entry?;
                values.entry(key).or_insert(value);
            }
        }
        Err(error) if error.not_found() => {}
        Err(error) => return Err(error.into()),
    }
    Ok(envy::prefixed(PREFIX).from_iter(values)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(serde::Deserialize)]
    struct TestSettings {
        port: u16,
        optional: Option<String>,
    }

    #[test]
    fn loads_environment_variables() {
        unsafe {
            std::env::set_var("POLAR_PORT", "8000");
        }
        let settings = load_settings::<TestSettings>().unwrap();
        assert_eq!(settings.port, 8000);
        assert_eq!(settings.optional, None);
    }
}
