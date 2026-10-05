# Third-party software

This repository contains a modified build derived from
[EasyEDALoader](https://github.com/expired6978/EasyEDALoader) v1.0.1.

- EasyEDALoader license: GNU General Public License v3.0.
- Copyright and authorship of the upstream project remain with its contributors.
- The modified source used for the bundled plugin is available in
  `vendor/EasyEDALoader/EasyEDA-Loader`.
- The complete GPL-3.0 license is included at `vendor/EasyEDALoader/LICENSE`
  and is displayed by the Windows installer.

The package also redistributes dependencies used by the plugin, including
Newtonsoft.Json 13.0.3 and Microsoft.Bcl.AsyncInterfaces 9.0.6. Their copyright
and license terms remain with their respective authors. The installer does not
download or execute code from an unverified third-party URL during installation.

The Python importer and EasyEDA Loader Server depend on
[altium-monkey](https://github.com/wavenumber-eng/altium_monkey), licensed under
GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later). Network
deployments must comply with the upstream license's Corresponding Source
requirements. See `server/LICENSE-NOTICE.md`.

