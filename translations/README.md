# Translations

`chira_template.ts` holds every text of the interface in English. To translate Chira:

1. Copy it to `chira_<code>.ts`, with one of the codes in `chira_i18n.LANGUAGES` (`es`, `pt_BR`, `ja`, …).
2. Fill it in with Qt Linguist, or any editor. Keep `{names}` as they are: they are filled in while running.
   `{s}` is the English plural ending; leave it out if your language has no use for it.
3. Try it: `lrelease chira_<code>.ts -qm ~/.config/chira/translations/chira_<code>.qm`, start Chira and pick the
   language in Settings → Look.
4. Send the `.ts` file in a pull request. The AppImage and Windows builds compile every `.ts` here.

The files that ship now were written by an AI and have not been checked by native speakers, so corrections are
welcome: edit the `<translation>` lines and send a pull request. `tests/test_translations.py` checks that every
file is complete and keeps its `{names}`.

After texts change, refresh the template: `lupdate *.py -ts translations/chira_template.ts` (and the same for each
language file, which keeps what is already translated).
