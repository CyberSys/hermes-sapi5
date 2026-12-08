# hermes-sapi5

Офлайн-озвучка для [Hermes Agent](https://github.com/NousResearch/hermes-agent) голосами Windows (Microsoft Speech API 5 / System.Speech). Без интернета, без API-ключей и без аккаунтов — только те голоса, что уже установлены в системе.

Плагин регистрирует TTS-провайдер `sapi5` и команду `/sapi5`, а список голосов показывает выпадающим списком в Hermes Desktop (Settings → Plugins → SAPI5). Синтез идёт в WAV; для голосовых «пузырей» в Telegram/Discord Hermes сам конвертирует его в Opus через ffmpeg.

## Требования

- Windows 10 / 11
- Hermes Agent 0.22 или новее
- Windows PowerShell 5.1 (входит в Windows)
- ffmpeg — только если нужны голосовые пузыри в мессенджерах (MP3/WAV-вложение работает и без него)

## Установка

```bash
git clone https://github.com/CyberSys/hermes-sapi5.git "$HOME/.hermes/plugins/sapi5"
```

Windows PowerShell:

```powershell
git clone https://github.com/CyberSys/hermes-sapi5.git "$env:USERPROFILE\.hermes\plugins\sapi5"
```

Затем:

```bash
hermes plugins enable sapi5
hermes config set tts.provider sapi5
```

Перезапусти Hermes Desktop (или `hermes gateway restart`) — после перезапуска провайдер появится в списке, а список голосов загрузится в процесс.

Проверка:

```bash
hermes chat -q "/sapi5 list"
hermes chat -q "Скажи вслух: проверка SAPI5"
```

## Выбор голоса

- **Hermes Desktop:** Settings → Plugins → SAPI5 → «SAPI5 voice» (enum со всеми установленными голосами) и «Speed».
- **Чат, любая платформа:** `/sapi5 list`, `/sapi5 use 23` (номер или имя), `/sapi5 current`.
- **CLI:** `hermes plugins config sapi5`.

Выбор хранится в `plugins.entries.sapi5.settings.voice` в `config.yaml`. Если в `tts.voice` задан голос, он имеет приоритет над настройкой плагина; если не задан ни один — берётся первый установленный голос (обычно `Microsoft Irina Desktop`), иначе голос Windows по умолчанию.

## Скорость

Поле «Speed» (0.5–2.0) переводится в SAPI rate (−10…+10). Глобальный `tts.speed`, если задан, перекрывает настройку плагина:

```bash
hermes config set tts.speed 1.1
```

## Обновление списка голосов

Список в `plugin.yaml` — снимок голосов той машины, где ставился плагин. После установки/удаления голосов в Windows обнови его:

```bash
python "$HOME/.hermes/plugins/sapi5/refresh_voices.py"
```

Скрипт читает установленные голоса через `voices.ps1` и переписывает только блок `choices` в манифесте (порядок: Irina → ru-RU → en-US → остальные). Подойдёт любой Python 3.9+, в том числе интерпретатор Hermes.

## Как это работает

```
text ──► speak.ps1 ──► System.Speech (SAPI5) ──► WAV ──► [ffmpeg] ──► Opus (voice bubble)
```

- `voices.ps1` — перечисление включённых голосов в JSON (используется `list_voices()` и командой `/sapi5`).
- `speak.ps1` — синтез в 16-bit PCM WAV; понимает точное имя голоса и подстроку, ограничивает rate, отдаёт внятные коды ошибок.
- `__init__.py` — провайдер `TTSProvider` (`name = "sapi5"`), `voice_compatible = True`, ленивый кеш голосов, настройки из плагина.

Провайдер не поддерживает потоковый PCM, поэтому в голосовом режиме Hermes синтезирует по предложениям — задержка на старте около секунды (плюс запуск PowerShell).

## Настройки плагина

| Ключ | Тип | По умолчанию | Смысл |
|---|---|---|---|
| `voice` | enum | `Microsoft Irina Desktop` | Голос для озвучки |
| `speed` | float | `1.0` | Множитель скорости, 0.5–2.0 |

## Устранение неполадок

- **Провайдера нет в списке Desktop** — не перезапущен процесс после установки: перезапусти Hermes Desktop или `hermes gateway restart`.
- **`voice not found`** — голос переименован/удалён; открой `/sapi5 list` и выбери заново, при необходимости прогони `refresh_voices.py`.
- **Нет звука, но файл создаётся** — проверь `hermes doctor`, устройство вывода Windows и что файл вообще играется (WAV открывается любым плеером).
- **Голосовые пузыри не появляются в Telegram** — нет ffmpeg в PATH; без него Hermes отправит обычный аудиофайл.
- **`PowerShell was not found on PATH`** — плагину нужен `powershell.exe` (Windows PowerShell 5.1); `pwsh` тоже поддерживается.

## Приватность

Текст не покидает машину: синтез выполняет локальный `System.Speech` в отдельном процессе PowerShell. Сетевых вызовов, ключей и телеметрии нет.

## Лицензия

MIT — см. [LICENSE](LICENSE).
