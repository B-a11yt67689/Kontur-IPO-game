# IPO backend

HTTP-сервис и постоянное хранение игровых сессий в PostgreSQL через SQLAlchemy,
psycopg и Alembic. `/health` подтверждает только ответ HTTP-процесса.

Проверено в Windows PowerShell на Python 3.12.10. Нужен установленный Python 3.12.
Команды ниже выполняются из папки `backend`.

## Окружение и зависимости

В примере указан проверенный путь Python из Microsoft Store. Если Python 3.12
установлен иначе, задайте в `$python312` полный путь к своему `python.exe`.

```powershell
$python312 = "$env:LOCALAPPDATA\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0\python.exe"
& $python312 --version
$venv = ".venv"
& $python312 -m venv $venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
& "$venv\Scripts\Activate.ps1"
python --version
python -m pip install -r requirements.txt
```

Политика RemoteSigned применяется только к текущему процессу PowerShell и позволяет
активировать локально созданную среду. После закрытия окна она не сохраняется.

Для разработки дополнительно установите тесты и Ruff:

```powershell
python -m pip install -r requirements-dev.txt
```

Версии прямых зависимостей закреплены. WebSocket лобби проверен на Python 3.12.5,
Uvicorn 0.54.0 и websockets 17.4.
Starlette 0.52.1 и AnyIO 4.9.0 также закреплены для совместимости TestClient
с HTTPX 0.28.1 без предупреждений об устаревшем API.
Для повторной проверки в чистой среде используйте `$venv = ".venv-readme"`
вместо `.venv` в блоке создания окружения, затем выполните остальные команды.

## Запуск

В терминале с активированным окружением:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Во втором окне PowerShell:

```powershell
$response = Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health
$response.StatusCode
$response.Headers['Content-Type']
$response.Content
```

Ожидается `200`, `application/json` и ровно `{"status":"ok"}`.
Повторный запрос возвращает тот же ответ. Аккаунт, БД и секретные переменные
не требуются. Остановка сервера: `Ctrl+C`.

## Локальный запуск API для фронтенда

| Сервис | Адрес в разработке |
| --- | --- |
| Фронтенд или страница проверки | `http://127.0.0.1:5173` |
| HTTP API | `http://127.0.0.1:8000` |
| WebSocket лобби | `ws://127.0.0.1:8000/sessions/{session_id}/lobby/ws` |
| PostgreSQL | `127.0.0.1:55432` |

1. Установите [зависимости](#окружение-и-зависимости). Создайте пустую БД
   `ipo` по разделу [локальной PostgreSQL](#локальная-postgresql) и задайте
   `DATABASE_URL` в том же окне PowerShell. База `ipo_test` нужна для pytest.
2. Из `backend` примените миграции к `ipo`. После `upgrade head` команды
   `current` и `heads` должны показывать одну ревизию.

   ```powershell
   python -m alembic upgrade head
   python -m alembic current
   python -m alembic heads
   ```

3. Выполните три присваивания `$env:` из раздела
   [входа администратора](#вход-администратора). Затем в том же окне задайте
   адрес фронтенда и запустите API этой командой.

   ```powershell
   $env:IPO_DEV_ORIGIN = 'http://127.0.0.1:5173'
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

   `IPO_DEV_ORIGIN` разрешает один точный origin (HTTP, `127.0.0.1` или
   `localhost`, явный порт разработки, отличный от 80). Для HTTP доступны `GET`, `POST`,
   `PUT` и заголовки `Authorization`, `Content-Type`. Используйте то же имя
   хоста в браузере, что и в настройке. `localhost` и `127.0.0.1` браузер
   считает разными origin. Для запуска API без CORS удалите переменную
   `IPO_DEV_ORIGIN` из окружения процесса. HTTP CORS применяется к запросу
   за [билетом WebSocket](#websocket-лобби).
4. Для проверки из браузера запустите во втором окне из `backend` страницу
   из `dev/`. Этот пример использует указанные в таблице порты.

   ```powershell
   python -m http.server 5173 --bind 127.0.0.1 --directory dev
   ```

5. Откройте `http://127.0.0.1:5173/`, войдите с локальным аккаунтом, создайте
   сессию и нажмите «Скопировать». Ссылка содержит UUID сессии. Откройте её
   в приватном окне, введите имя и подключитесь. Должны появиться имя
   участника и состояние «Обновления подключены». Откройте ту же ссылку ещё раз
   и войдите под другим именем. В уже открытом лобби появится новый участник.

Для прохождения акта откройте приглашение в четырёх отдельных контекстах браузера.
Администратор запускает подготовку и назначает капитана по UUID с экрана участника.
Игроки выбирают роли, администратор запускает акт. CMO подтверждает маркетинг,
CFO открывает финансы, управляет кредитами и закрывает акт. Остальные участники
видят изменения через WebSocket. Перезагрузка вкладки восстанавливает участника и его экран.

Для своего фронтенда запустите dev-сервер вместо страницы проверки и
передайте клиенту HTTP- и WS-адреса из таблицы. Сформируйте ссылку по маршруту
своего фронтенда с UUID из ответа `POST /sessions`. После
`POST /sessions/{session_id}/participants` используйте выданный личный ключ
участника для `GET /sessions/{session_id}/lobby` и запроса билета WS.
`.env.example` содержит вымышленные значения. Пароли, хеши и ключи подписи
задаются в окружении процесса API.

## Проверки

Из `backend` с активированным окружением:

Перед полным запуском подготовьте отдельную пустую тестовую БД и задайте
`TEST_DATABASE_URL` по инструкции ниже. Отсутствующая настройка приводит к ошибке
интеграционных тестов, а не к их пропуску.

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

`tests/test_end_to_end_scenario.py` проверяет полный сценарий IPO-009 на настоящей
PostgreSQL: администратор создаёт две сессии, несколько независимых HTTP/WebSocket
клиентов присоединяются, после обновления клиента личность восстанавливается по
сохранённому credential, затем администратор запускает подготовку. Проверяются
снимки и обновления WebSocket, сохранённый статус и участники, а также изоляция
сессий и credential. Этот тест использует отдельные HTTP/WebSocket-клиенты.
Контракт для браузера описан в разделе [«WebSocket лобби»](#websocket-лобби).
Отдельный запуск из `backend`:

```powershell
python -m pytest tests/test_end_to_end_scenario.py
```

Успешный результат — `1 passed`, HTTP `201` при создании/входе, идентичность
с прежним ID после «обновления», снимки и обновления WebSocket с ID только своей
сессии при запуске подготовки в обеих сессиях, а также соответствующие участники
и статусы в PostgreSQL. Полный `python -m pytest` дополнительно выполняет остальные
backend-тесты.

Выход из окружения: `deactivate`.

## Локальная PostgreSQL

Нужен PostgreSQL 13+ (`gen_random_uuid()` доступна без расширений). Проверено на
Windows, PostgreSQL 18.3 и Python 3.12.10. Docker не требуется. Установите PostgreSQL
с официального сайта, если его ещё нет. Следующий пример создаёт **новый** локальный
кластер; не указывайте каталог существующего кластера. Команды из `backend`:

```powershell
$pgBin = 'C:\Program Files\PostgreSQL\18\bin'
$pgData = Join-Path $env:LOCALAPPDATA 'ipo-local-postgres'
if (Test-Path $pgData) { throw 'Выберите новый каталог для кластера' }
& "$pgBin\initdb.exe" -D $pgData -U ipo -A scram-sha-256 --pwprompt --encoding=UTF8 --locale=C
& "$pgBin\pg_ctl.exe" -D $pgData -l "$pgData\server.log" -o '-h 127.0.0.1 -p 55432' -w start
& "$pgBin\createdb.exe" -h 127.0.0.1 -p 55432 -U ipo -W ipo
& "$pgBin\createdb.exe" -h 127.0.0.1 -p 55432 -U ipo -W ipo_test
```

`--pwprompt` задаёт пароль интерактивно, `-W` запрашивает его для создания БД.
Если порт занят, выберите свободный и измените его во всех командах и URL.
При наличии своей PostgreSQL достаточно создать две отдельные базы с правами
на создание таблиц; настройку существующих служб менять не нужно.

`.env.example` содержит только вымышленные настройки. Файлы `.env` автоматически
не загружаются. Задайте переменные в текущем PowerShell. Следующий вариант запрашивает
пароль без отображения и кодирует специальные символы для URL:

```powershell
$credential = Get-Credential -UserName ipo -Message 'Пароль локальной PostgreSQL'
$dbPassword = [Uri]::EscapeDataString($credential.GetNetworkCredential().Password)
$env:DATABASE_URL = "postgresql+psycopg://ipo:${dbPassword}@127.0.0.1:55432/ipo"
$env:TEST_DATABASE_URL = "postgresql+psycopg://ipo:${dbPassword}@127.0.0.1:55432/ipo_test"
Remove-Variable dbPassword, credential
python -m alembic upgrade head
python -m alembic upgrade head
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

Не выводите переменные с URL и не сохраняйте настоящие пароли в коде или Git.
Миграции читают `DATABASE_URL`. Приложение не создаёт таблицы при запуске.
Alembic можно откатить командой `python -m alembic downgrade base`; она удаляет
`game_sessions` вместе с её данными, поэтому используйте её только намеренно.

Тесты читают **только явно заданную** `TEST_DATABASE_URL`; имя базы должно
заканчиваться на `_test`, база должна отличаться от `DATABASE_URL`, её схема `public`
должна быть пустой. Тесты откажутся менять непустую схему. Они применяют миграцию
дважды, создают данные и в конце удаляют только созданные ими таблицы откатом
миграции и удалением `alembic_version`. Используйте выделенную БД без других
пользователей/параллельных запусков. После аварийного прерывания проверьте остатки
вручную или создайте новую пустую тестовую БД; автоматического сброса чужих данных нет.
Только HTTP-проверку можно выполнить без БД: `python -m pytest tests/test_health.py`.

Остановка созданного кластера (из того же окна PowerShell):

```powershell
& "$pgBin\pg_ctl.exe" -D $pgData -m fast -w stop
```

## Использование хранения и ограничения модели

`create_database_engine()` из `app.database` читает `DATABASE_URL` при вызове,
не при импорте HTTP-приложения. Владелец engine освобождает пул через `dispose()`.
`with transaction(engine) as session:` открывает ORM-сессию, фиксирует успешную
операцию, откатывает исключение и закрывает сессию. Внутри можно вызвать
`session.add(GameSession(name="Команда"))` из `app.models`.

Одна сессия соответствует одной команде. PostgreSQL генерирует UUID и время
`TIMESTAMP WITH TIME ZONE`; обязательность всех полей и уникальность UUID
защищены БД. Названия могут повторяться. CHECK-ограничение `ck_game_sessions_name_length`
ограничивает текстовое поле 255 символами; API дополнительно удаляет пробелы
по краям и отклоняет пустое название. Миграция `0002_session_name_length`
проверяет существующие данные и откажется применяться при названиях длиннее 255;
она не обрезает и не удаляет их. Такие данные нужно согласованно исправить
перед повторным применением миграции.
Статус хранится текстом с начальным значением `lobby`; администратор может
перевести сессию в `preparation` через API. Ограничение на набор статусов
в БД не вводится.
Участники хранятся отдельно в `participants` и связаны с сессией через внешний ключ.
Миграция `0003_participants` добавляет эту таблицу; отображаемые имена не уникальны.

Документация: [SQLAlchemy + psycopg](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg),
[Alembic](https://alembic.sqlalchemy.org/en/latest/tutorial.html).


## Создание сессии через API

Endpoint требует Bearer-токен администратора. Перед запросом задайте `DATABASE_URL` и примените
`python -m alembic upgrade head`, как описано выше. Затем запустите сервер.
В этом же окне сначала настройте администратора по следующему разделу.

```powershell
$body = @{ name = '  Команда 1  ' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/sessions `
    -Headers @{ Authorization = "Bearer $($login.access_token)" } `
    -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

Ожидается `201 Created` и JSON с `id` (UUID), `name` (`Команда 1`),
`status` (`lobby`) и `created_at` (ISO 8601 с часовым поясом). Допустимо
1–255 символов после удаления пробельных символов по краям. Одинаковые названия
создают разные UUID. Пустое, слишком длинное или отсутствующее название,
нестроковое значение и дополнительные поля (в том числе `id`, `status`,
`created_at`) возвращают `422` без записи.

Ответ создаётся из серверных defaults после `flush` и возвращается только после
успешного commit. При ошибке подключения, записи или commit возвращается `503`
с `{"detail":"Session creation unavailable"}` без SQL, DSN и traceback.
ORM-сессия закрывается, engine освобождается после каждого запроса.
`/health` продолжает работать независимо от настройки и доступности БД.

`python -m pytest tests/test_sessions.py` проверяет API на настоящей выделенной
PostgreSQL с теми же требованиями к `TEST_DATABASE_URL`, что и полный набор.
В том числе тесты читают запись через новый engine после ответа, вызывают
реальную ошибку записи и отложенную до commit ошибку PostgreSQL и проверяют откат.

## Начало подготовки сессии

Только администратор с действующим Bearer-токеном может начать подготовку:

```powershell
Invoke-RestMethod -Method Post `
    -Uri "http://127.0.0.1:8000/sessions/$sessionId/preparation/start" `
    -Headers @{ Authorization = "Bearer $($login.access_token)" }
```

Для статуса `lobby` endpoint возвращает `200` и состояние сессии со статусом
`preparation`. Подписанные WebSocket-клиенты получают обновлённый снимок лобби;
HTTP-снимок лобби также показывает новый статус. Повторный запрос возвращает
тот же текущий статус без повторного изменения; он также повторно публикует
актуальный снимок, чтобы восстановить уведомление после временной ошибки.
Подписчики могут получить тот же снимок повторно. Неизвестный UUID возвращает
`404`, неверная или отсутствующая авторизация — `401`. Параллельные запросы
сериализуются блокировкой строки в PostgreSQL.

## Снимок подготовки

`GET /sessions/{session_id}/preparation` требует `Authorization: Bearer <participant_credential>`
участника указанной сессии. При статусе `preparation` ответ `200` содержит `id` (UUID),
`name`, `status` (`preparation`), `participants` (список объектов с `id` и
`display_name` в порядке присоединения), `captain_participant_id` (UUID или `null`)
и объект `roles` с четырьмя обязательными полями `cto`, `cmo`, `people`, `cfo`.
Каждое поле роли содержит UUID её владельца или `null`. ID капитана и владельцев
ролей ссылаются на записи из `participants` этого же снимка. При повторном подключении
запрос с сохранённым credential возвращает актуальные сохранённые назначения.

Отсутствующий, недействительный или выданный для другой сессии credential даёт
`401` с `WWW-Authenticate: Bearer`. Для неизвестного UUID сессии ответ также `401`.
С действующим credential своей сессии запрос на любом этапе, кроме `preparation`,
включая `lobby`, даёт `409` с `{"detail":"Session is not in preparation"}`.

## Вход участника в сессию

Участник присоединяется по UUID приглашённой сессии; отдельный публичный список
сессий и дополнительные права для участника в этом API не вводятся. Имя является
только отображаемой подписью: совпадающие имена создают разные записи с разными
ID и учётными данными и не дают доступа к чужой записи.

```powershell
$sessionId = 'UUID сессии из приглашения'
$body = @{ display_name = 'Аналитик' } | ConvertTo-Json
$participant = Invoke-RestMethod -Method Post `
    -Uri "http://127.0.0.1:8000/sessions/$sessionId/participants" `
    -ContentType 'application/json; charset=utf-8' `
    -Body ([Text.Encoding]::UTF8.GetBytes($body))
# Не выводите participant_credential; сохраните его на клиенте для восстановления.
```

`POST /sessions/{session_id}/participants` принимает `display_name` длиной
1–255 символов после обрезки пробелов и возвращает `201` с `id`,
`display_name`, случайным `participant_credential` и `token_type="bearer"`.
Секрет показывается только при присоединении. Сервер хранит только SHA-256 digest
случайного токена, не сам bearer credential. Клиенту необходимо сохранить его
в собственном защищённом хранилище, чтобы восстановить личность после обновления
страницы или переподключения.

Для восстановления клиент передаёт этот credential как Bearer-токен:

```powershell
$identity = Invoke-RestMethod -Method Get `
    -Uri "http://127.0.0.1:8000/sessions/$sessionId/participants/me" `
    -Headers @{ Authorization = "Bearer $($participant.participant_credential)" }
```

`GET /sessions/{session_id}/participants/me` возвращает ID, отображаемое имя и
время создания; credential в этом ответе отсутствует. Неверный, отсутствующий
или относящийся к другой сессии credential даёт `401`; неизвестная сессия при
присоединении даёт `404`. Невалидное имя даёт `422`, недоступность БД —
санитизированный `503`. Идентичность определяется только случайным credential,
а не именем.

Авторизованный участник получает актуальный снимок лобби обычным HTTP-запросом:

```powershell
$lobby = Invoke-RestMethod -Method Get `
    -Uri "http://127.0.0.1:8000/sessions/$sessionId/lobby" `
    -Headers @{ Authorization = "Bearer $($participant.participant_credential)" }
```

`GET /sessions/{session_id}/lobby` возвращает ID и имя сессии, её текущий статус,
а также ID и отображаемое имя всех её участников. Credential нужен в Bearer
заголовке, но credential и его digest в ответ не включаются. Неизвестная сессия
даёт `404`; отсутствующий, неверный или относящийся к другой сессии credential —
`401`. Это разовый HTTP-снимок; новый запрос после переподключения получает
актуальный список.

## WebSocket лобби

Установите зависимости через `python -m pip install -r requirements.txt`.
Uvicorn автоматически выбирает установленный `websockets`. Подготовьте БД и
настройте администратора по разделам [«Локальная PostgreSQL»](#локальная-postgresql)
и [«Вход администратора»](#вход-администратора), затем запустите из `backend`:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Подключайтесь к `/sessions/{session_id}/lobby/ws`. При соединении сервер отправляет
такой же снимок, как HTTP endpoint, а после присоединения нового участника рассылает
обновлённый снимок всем подключённым участникам этой сессии. Переподключение
также сразу возвращает актуальное состояние. Доступ остаётся ограничен ID
сессии; неверный или выданный для другой сессии credential отклоняется до
принятия WebSocket-соединения.

Из браузера вызовите `POST /sessions/{session_id}/lobby/ws-ticket` без тела с
`Authorization: Bearer <participant_credential>`. Ответ `200` содержит
`ticket` и `expires_in: 30` и помечен `Cache-Control: no-store`. Билет
выдаётся участнику запрошенной сессии, действует 30 секунд для открытия
WebSocket этой сессии и может быть использован повторно до истечения срока.
Отсутствующий, неверный или относящийся к другой сессии credential даёт `401`.
Подпись билета использует производный ключ из `JWT_SIGNING_KEY`.

```javascript
async function openLobby(apiOrigin, sessionId, participantCredential, onSnapshot) {
  const path = `/sessions/${sessionId}/lobby`;
  const response = await fetch(new URL(`${path}/ws-ticket`, apiOrigin), {
    method: "POST",
    headers: { Authorization: `Bearer ${participantCredential}` },
  });
  if (!response.ok) throw new Error(`Lobby ticket request failed (${response.status})`);
  const { ticket } = await response.json();

  const url = new URL(`${path}/ws`, apiOrigin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  const socket = new WebSocket(url, ["ipo-lobby-v1", `ticket.${ticket}`]);
  socket.addEventListener("message", ({ data }) => onSnapshot(JSON.parse(data)));
  return socket;
}
```

Сервер согласует `ipo-lobby-v1`. При переподключении вызовите `openLobby`
снова, чтобы получить свежий билет и текущий состав. Bearer credential
передаётся только в заголовке HTTP-запроса к API, а билет только в списке
предлагаемых subprotocol. При настройке журналов прокси исключайте заголовки
`Authorization` и `Sec-WebSocket-Protocol` и тело ответа с билетом.

Для действующих небраузерных клиентов при handshake по-прежнему поддерживаются
`Authorization: Bearer <credential>` и `ipo-participant.<credential>`.
Сервер принимает такое соединение без согласованного subprotocol.
Эти способы проверяет [сетевой сценарий](#проверка-через-uvicorn).

Снимок содержит только ID и отображаемые имена участников, ID, имя и статус сессии.
Credential и его digest в снимок не включаются. Отключение клиента удаляет его
из рассылки. Переход в подготовку реализован через API выше. Доступен первый
API-срез экономического акта: старт, снимок, первая покупка стратегии найма
и предпросмотр P&L. Полный цикл актов и пользовательский интерфейс пока
не реализованы.

### Проверка через Uvicorn

Используйте отдельную PostgreSQL БД с именем, оканчивающимся на `_test`, и
вымышленные учётные данные. Укажите URL этой БД в `TEST_DATABASE_URL` по примеру
из раздела [«Локальная PostgreSQL»](#локальная-postgresql). В отдельном PowerShell
из `backend` примените миграции и запустите сетевую проверку:

```powershell
$env:DATABASE_URL = $env:TEST_DATABASE_URL
python -m alembic upgrade head
python smoke_lobby_websocket.py
```

Клиенту достаточно `requirements.txt`. Скрипт запускает Uvicorn на свободном
порту `127.0.0.1`, задаёт вымышленные данные администратора и останавливает сервер
после проверки. Он проверяет `101`, первый снимок, рассылку при входе второго
участника, переподключение и `403` для чужого или отсутствующего credential.
Сессии и участники остаются в проверочной БД. Для `pytest` используйте другую
пустую БД `*_test`.

`python -m pytest tests/test_participants.py` проверяет присоединение,
восстановление после нового HTTP-клиента, отдельные идентичности при совпадающих
именах, изоляцию по сессии, ошибки авторизации и отсутствие исходного credential
в PostgreSQL и в снимке лобби. `python -m pytest tests/test_lobby_websocket.py`
проверяет WebSocket-снимок и обновления, авторизацию handshake, переподключение,
отключение, область и срок действия браузерного билета и отсутствие
секретов в снимке.

## Вход администратора

В предварительной модели используется один администратор из окружения.
Войти можно через HTTP или локальную страницу проверки. Используются
PyJWT 2.10.1 и argon2-cffi 25.1.0. Argon2 — рекомендуемый алгоритм в
[официальном руководстве FastAPI](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/).
Готовая библиотека Argon2 проверяет хеш; криптография приложения не реализуется.

В окне запуска сервера задайте три переменные. Пароль вводится без отображения,
хеш и случайный ключ передаются из дочернего Python в переменные PowerShell
без вывода в консоль. Не сохраняйте эти значения в репозитории или истории команд:

```powershell
$env:ADMIN_USERNAME = Read-Host 'Логин администратора'
$env:ADMIN_PASSWORD_HASH = python -c "from getpass import getpass; from argon2 import PasswordHasher; p=getpass('Admin password: '); assert p, 'Password must not be empty'; print(PasswordHasher().hash(p))"
$env:JWT_SIGNING_KEY = python -c "import secrets; print(secrets.token_urlsafe(48))"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`ADMIN_USERNAME` — непустая строка; `ADMIN_PASSWORD_HASH` — корректный Argon2-хеш
непустого пароля; `JWT_SIGNING_KEY` — случайный секрет минимум 32 байта UTF-8
(проверка длины не доказывает случайность, используйте генератор выше).
Переменные читаются при запросе, `.env` автоматически не загружается.
При отсутствующей или испорченной настройке вход и защищённый доступ дают `401`.
Ключа по умолчанию нет. `/health` не требует этих настроек и не обращается к БД.

Во втором окне выполните JSON-вход, затем команду создания сессии выше:

```powershell
$credential = Get-Credential -Message 'Администратор IPO'
$body = @{ username = $credential.UserName; password = $credential.GetNetworkCredential().Password } | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/auth/login `
    -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
Remove-Variable body, credential
# Не выводите access_token: используйте $login в Authorization при создании сессии.
```

Успех входа: `200` с `access_token`, `token_type="bearer"`, `expires_in=1800`.
JWT содержит только логин в `sub` и срок в `exp`; содержимое JWT доступно читателю
токена, пароль и хеш туда не включаются. Подпись HS256 фиксирована сервером;
`sub` и `exp` обязательны, `sub` должен совпадать с настроенным администратором.
Неверный логин или пароль дают одинаковый `401 {"detail":"Invalid credentials"}`.
Некорректное тело входа даёт `422 {"detail":"Invalid login request"}` без отражения
введённых данных. Отсутствующий, просроченный, подменённый или некорректный Bearer
даёт `401` до обращения к БД и создания записи. После истечения 30 минут войдите
повторно. Смена ключа аннулирует прежние токены; смена пароля сама по себе их
не отзывает. Индивидуальный отзыв, rate limiting и аудит входов пока не реализованы.
Для доступа вне loopback требуется HTTPS на уровне развёртывания.

`python -m pytest tests/test_auth.py` проверяет вход, JWT, безопасные ошибки
и отказы с проверкой отсутствия записи на выделенной PostgreSQL. Полный набор
сохраняет прежние проверки IPO-001–003 и использует настоящий вход для API-тестов.

## Расчёт P&L

`app.pnl.calculate_act_pnl(PnlInputs(...))` — чистый расчёт одного акта без обращения
к БД. Неизменяемый `PnlInputs` принимает `act_number` (целое 1–7), `clients`
(целое от нуля), а также `average_price`, `orders_per_client`,
`advertising_budget`, `marketing_payroll`, `development_payroll`,
`support_payroll`, `balance_at_start` как конечные `Decimal`. Все значения,
кроме начального баланса, должны быть неотрицательными. `bool` в целочисленных
полях, `float` и другие типы вместо `Decimal` отклоняются с `TypeError`;
недопустимые значения — с `ValueError`.

`PnlResult` содержит `arpc`, `gross_revenue`, `total_cogs`, `operating_costs`,
`result`, `balance_after_result`, а также серверные константы `unit_cogs` и
`business_costs`. Константы актов 1–7 взяты из строк 8 и 14 листа `8 PnL`:
`1; 1.1; 1.2; 1.3; 1.35; 1.4; 1.45` и `30; 45; 60; 80; 100; 120; 140`.
ARPC равен цене, умноженной на покупки на клиента; выручка — ARPC, умноженному
на клиентов; CoGS — покупкам на клиента, умноженным на клиентов и себестоимость
заказа. Operating Costs складывает три ФОТ и расходы на бизнес. Из выручки
вычитаются CoGS, реклама (ровно один раз) и Operating Costs. Финансовый результат
прибавляется к начальному балансу; отрицательные результат и баланс допустимы.

Вычисления используют Decimal без преобразования во float и без округления
до копеек; действует текущий контекст Decimal. Число клиентов и расходы передаются
готовыми: расчёт клиентской базы, ФОТ, кредитов и условия банкротства эта функция
не определяет. Например, входы Excel для первого акта дают ARPC `2.47`, выручку
`103.74`, CoGS `54.60`, Operating Costs `190`, результат `-140.86` и остаток
`534.14` при начальном балансе `675`.

Проверка без БД из `backend`: `python -m pytest tests/test_pnl.py`.

## Запуск первого акта

`POST /sessions/{session_id}/acts/1/start` требует Bearer администратора.
Отправьте запрос без тела, с `{}` или `null`. Любые поля тела, включая
`roll`, `balance` и `action_points`, дают `422`.

Первый запуск доступен в `preparation`, когда назначены капитан и все четыре
роли `cto`, `cmo`, `people`, `cfo`. Сервер сохраняет один бросок d10, состояние
акта и статус `act_one` в общей транзакции. При старте доступны 675.00 денег,
60 клиентов, 130 очков действий, две junior-команды, уровень найма 0,
вместимость 2 и три эксперимента на команду. Бонус 1 добавляет 10 очков действий,
бонус 9 — 10 клиентов. Остальные восемь бонусов сохраняются как доступное
одноразовое право; их активация пока не реализована.

Успех — `200` со снимком: `session_id`, `act_number=1`, `status="act_one"`,
`started_at` с часовым поясом, `balance` строкой Decimal, `clients`,
`action_points`, `hiring_level`, `hiring_capacity`,
`hired_development_team_grades`, `experiments_per_development_team`, `metrics` и
`starting_bonus {roll, code, description, available}`. Для бонусов 1 и 9
`available=false`. Credential и digest в ответ не включаются.

Повторный и параллельный запрос возвращает текущие сохранённые значения,
включая последующие покупки, без нового броска или начисления ресурсов.
Неизвестная сессия даёт `404`, неподходящая фаза, неготовая команда либо
отсутствующее состояние при статусе `act_one` — `409`. Неавторизованный запрос
получает `401` до доступа к БД. Сбой подключения, записи или commit даёт
санитизированный `503` с откатом всей транзакции.

После commit сервер публикует актуальный статус в WebSocket лобби. Ошибка
публикации сохраняет успешный HTTP-результат; повтор может обновить лобби.
Рассылка работает в одном процессе приложения. Миграция
`0006_act_one_states` добавляет отдельную таблицу состояния с каскадом при
удалении сессии. Проверки: `python -m pytest tests/test_act_one_start.py` на
выделенной PostgreSQL по инструкции выше.

## Получение снимка первого акта

`GET /sessions/{session_id}/acts/1` возвращает тот же `ActOneSnapshot` с
текущими сохранёнными ресурсами, бонусом и покупками. Передайте Bearer credential
участника этой сессии; роль не обязательна. Администраторский JWT не заменяет
credential участника. Снимок доступен после повторного подключения и не меняет
состояние, не бросает кубик и не начисляет ресурсы.

Поле `metrics` обязательно в снимках запуска акта, чтения и покупки стратегии
найма. Оно содержит пять ключей: `orders_per_client`, `average_price`,
`payment_conversion`, `retention` и `virality`. У каждого ключа `position`
содержит целую позицию от 1 до 20 из сохранённого состояния сессии, а `value` —
точное значение Decimal из соответствующей шкалы в виде строки JSON. Например,
на второй позиции `payment_conversion` равна `{"position": 2, "value": "0.065"}`.

Без/неверный/чужой credential и неизвестная сессия дают одинаковый
`401` с `WWW-Authenticate: Bearer`. Только участник своей сессии получает `409`
до первого акта, после него или при отсутствии сохранённого состояния.
Авторизация, фаза и состояние читаются одним согласованным SELECT.
Ошибки БД возвращают санитизированный `503`. Проверка на выделенной PostgreSQL:
`python -m pytest tests/test_act_one_snapshot.py`.

## Применение стартового бонуса метрики

`POST /sessions/{session_id}/acts/1/starting-bonus/metric/apply` доступен
назначенному капитану по Bearer credential участника в любой момент первого
акта. Капитан может занимать любую игровую роль или играть без роли.
Передайте пустое тело, `null` или `{}`. Любое поле в теле даёт `422`.

Сервер выбирает метрику по сохранённому броску. Результаты 2, 3, 4, 5 и 6
соответствуют `virality`, `retention`, `orders_per_client`, `average_price` и
`payment_conversion`. Одна транзакция продвигает выбранную метрику на одну
позицию и устанавливает `starting_bonus.available` в `false`. Команда возвращает
`200` и актуальный `ActOneSnapshot`. Повтор после успеха, в том числе после
перехода с позиции 19 на 20, возвращает текущий снимок. При одновременных
нажатиях строковая блокировка сессии обеспечивает один шаг.

Отсутствующий, неверный или чужой credential, администраторский JWT и
неизвестная сессия дают `401`. Участник своей сессии без полномочий капитана
получает `403`. Неактивный первый акт, отсутствующее состояние, бросок за
пределами 2–6 или доступный бонус при позиции 20 дают `409`. При конфликте
сессия сохраняет позицию и право на бонус. Ошибки БД дают `503`.

Проверка на PostgreSQL — `python -m pytest tests/test_act_one_metric_bonus.py`.

## Первая покупка стратегии найма

`POST /sessions/{session_id}/acts/1/hiring/upgrade` доступен участнику своей
сессии с ролью `people` по participant Bearer. Капитан, другие роли и
администраторский JWT сами по себе это право не дают. Тело отсутствует,
`null` или `{}`; клиентские поля, включая цену и уровень, возвращают `422`.

В `act_one` первая покупка стоит ровно 30 очков действий, повышает уровень
найма 0→1 и вместимость 2→3. Фактический состав остаётся две junior-команды;
деньги, клиенты, эксперименты и стартовый бонус сохраняются. Повторные и
параллельные запросы возвращают текущий снимок `ActOneSnapshot` с `200` и не
списывают очки повторно, в том числе когда после покупки осталось меньше 30 AP.
Повторный start и новое подключение также возвращают сохранённую покупку.

Без/неверный/чужой credential и неизвестная сессия дают одинаковый `401` с
`WWW-Authenticate: Bearer`; свой участник без `people` получает `403`.
Авторизация и роль проверяются до фазы. Неактивный первый акт, отсутствие
состояния или недостаток очков до первой покупки дают `409` без изменений.
Строковая блокировка сессии сериализует покупку с запуском акта; состояние
читается после получения блокировки. Ошибки записи/commit возвращают
санитизированный `503` с полным откатом. Проверки на выделенной PostgreSQL:
`python -m pytest tests/test_act_one_hiring.py`.

## Предпросмотр P&L первого акта

`POST /sessions/{session_id}/acts/1/pnl/preview` доступен участнику своей
сессии с ролью `cfo` по participant Bearer. Запрос вычисляет P&L по готовым
входам и возвращает расчёт, сохраняя фазу и ресурсы сессии.

Обязательны `clients`, `advertising_budget` и `marketing_payroll`. Остальные четыре
поля можно пропускать независимо друг от друга. Для пропущенного `average_price`
сервер берёт текущий средний чек из снимка первого акта этой сессии. Для пропущенного
`orders_per_client` он берёт из того же снимка текущее число заказов на клиента.
При пропуске `development_payroll` сервер суммирует ставки фактически нанятых команд
разработки из снимка акта. При пропуске `support_payroll` сервер рассчитывает ФОТ
поддержки по числу `clients` в запросе. Для каждого явно переданного поля сервер
использует значение CFO, включая ноль и дробные значения. Явный `null` даёт `422`.

Пример запроса с обеими суммами:

```json
{
  "average_price": "1.9",
  "orders_per_client": "1.3",
  "clients": 42,
  "advertising_budget": "0",
  "marketing_payroll": "10",
  "development_payroll": "90",
  "support_payroll": "60"
}
```

`clients` — строго целое число от нуля; bool, дробные числа и строки
не принимаются. Остальные поля — конечные неотрицательные Decimal, передаваемые
JSON-числом или строкой. Сервер задаёт акт 1 и начальный баланс из сохранённого
состояния; поля `act_number`, `balance_at_start` и любые дополнительные поля
запрещены. Неверные значения, NaN/Infinity (включая сырой нестандартный JSON),
malformed JSON и непредставимые при расчёте Decimal дают безопасный `422`.
Ошибки валидации всех новых POST-команд первого акта возвращают общий detail
`Invalid act one request`, чтобы не отражать невалидные числовые значения.

Успех — `200` с `arpc`, `gross_revenue`, `unit_cogs`, `total_cogs`,
`business_costs`, `operating_costs`, `result`, `balance_after_result`.
Все Decimal сериализуются строками без дополнительного округления до копеек.
Пример при сохранённом балансе 675.00 даёт результат -140.86 и остаток 534.14.
Отрицательные результат и расчётный остаток допустимы. Предпросмотр не записывает
P&L, не меняет баланс/AP/клиентов/команды/бонусы и не завершает акт.

Auth/role проверяются до фазы: `401` для отсутствующего/неверного/чужого
credential, admin JWT и неизвестной сессии, `403` для своей другой роли,
`409` вне активного первого акта или без состояния, санитизированный `503`
при ошибке БД. Авторизация, роль, фаза и состояние читаются одним SELECT.
Проверки: `python -m pytest tests/test_act_one_pnl.py`.

## Предпросмотр маркетингового сценария для CFO

`POST /sessions/{session_id}/acts/1/marketing/preview` доступен участнику
своей сессии с назначенной ролью `cfo`. Передайте participant credential в
`Authorization: Bearer ...`. Сессию должен создать администратор, в подготовке
должны быть назначены капитан и все четыре роли, а первый акт — запущен.

Сначала получите сохранённое состояние своей сессии:

```sh
curl --request GET \
  'http://localhost:8000/sessions/<SESSION_ID>/acts/1' \
  --header 'Authorization: Bearer <PARTICIPANT_CREDENTIAL>'
```

Замените `<SESSION_ID>` идентификатором своей сессии, а
`<PARTICIPANT_CREDENTIAL>` — credential её участника с ролью CFO.
Примеры ниже рассчитаны для снимка с 60 клиентами, балансом `"675.00"`,
двумя Junior-командами разработки и исходными метриками: средний чек `"1.9"`,
заказы на клиента `"1.2"`, конверсия `"0.06"`, удержание `"0.3"`,
виральность `"0.06"`. Стартовый бонус метрики ещё не применён; в проверке
примеров выпал бонус 6 (`payment_conversion`), который оставлен доступным.
Если текущий снимок отличается, прогноз будет рассчитан по его значениям.

Тело запроса содержит обязательный массив `seo_team_grades`; пустой массив
разрешён. Каждый грейд — `"junior"`, `"middle"` или `"senior"`.
`advertising` необязателен: поле можно пропустить или передать `null`.
Если объект передан, обязательны все три поля: `grade`, `roll` (целое 1–20)
и `advertising_clients` (целое от 0). Для целых полей bool, строки и дробные
JSON-числа запрещены. Дополнительные поля в теле и в кампании запрещены.
Акт, баланс, текущие метрики, ФОТ разработки и поддержки определяет сервер.

Одна SEO Junior и одна рекламная Junior, бросок 11 и 750 привлечённых:

```sh
curl --request POST \
  'http://localhost:8000/sessions/<SESSION_ID>/acts/1/marketing/preview' \
  --header 'Authorization: Bearer <PARTICIPANT_CREDENTIAL>' \
  --header 'Content-Type: application/json' \
  --data-raw '{"seo_team_grades":["junior"],"advertising":{"grade":"junior","roll":11,"advertising_clients":750}}'
```

Полный ответ `200` для указанного исходного снимка:

```json
{
  "marketing": {
    "seo_clients": 300,
    "advertising_clients": 750,
    "advertising_budget": "97.50",
    "marketing_payroll": "20"
  },
  "paying_clients": {
    "retained": 18,
    "viral": 4,
    "new_paying": 63,
    "clients_at_end": 85
  },
  "pnl": {
    "arpc": "2.28",
    "gross_revenue": "193.80",
    "unit_cogs": "1",
    "total_cogs": "102.0",
    "business_costs": "30",
    "operating_costs": "160",
    "result": "-165.70",
    "balance_after_result": "509.30"
  }
}
```

`marketing.seo_clients` и `marketing.advertising_clients` — трафик до
платёжной конверсии. В этом запросе это 300 и 750. Рекламный бюджет равен
750 × 0.13 = 97.50; ФОТ двух маркетинговых команд — 20.

`paying_clients` содержит целые группы платящих: `retained` — удержанные,
`viral` — привлечённые вирально, `new_paying` — конверсия суммы SEO- и
рекламного трафика, `clients_at_end` — сумма трёх групп. Каждая группа
округляется вверх отдельно. Именно `clients_at_end` используется для P&L и
расчёта поддержки, а не сумма трафика до конверсии.

Минимальный запрос с той же SEO Junior без рекламы:

```sh
curl --request POST \
  'http://localhost:8000/sessions/<SESSION_ID>/acts/1/marketing/preview' \
  --header 'Authorization: Bearer <PARTICIPANT_CREDENTIAL>' \
  --header 'Content-Type: application/json' \
  --data-raw '{"seo_team_grades":["junior"]}'
```

Полный ответ `200` при том же исходном снимке:

```json
{
  "marketing": {
    "seo_clients": 300,
    "advertising_clients": 0,
    "advertising_budget": "0",
    "marketing_payroll": "10"
  },
  "paying_clients": {
    "retained": 18,
    "viral": 4,
    "new_paying": 18,
    "clients_at_end": 40
  },
  "pnl": {
    "arpc": "2.28",
    "gross_revenue": "91.20",
    "unit_cogs": "1",
    "total_cogs": "48.0",
    "business_costs": "30",
    "operating_costs": "150",
    "result": "-106.80",
    "balance_after_result": "568.20"
  }
}
```

Без рекламной команды рекламный трафик и бюджет равны 0, ФОТ маркетинга — 10.
Если передать рекламную команду с `advertising_clients: 0`, её зарплата всё
равно войдёт в ФОТ.

Все Decimal в ответе передаются JSON-строками без дополнительного округления;
счётчики клиентов — JSON-числа. `pnl.balance_after_result` — прогнозный баланс
после результата этого сценария. Он не записывается в сессию: оба запроса
сохраняют баланс `"675.00"`, клиентов, команды, очки действий и бонус.
Предпросмотр допускает гипотетический состав без проверки доступности найма
и лимитов стратегии; он не покупает команды и не завершает акт.

Для отсутствующего, неверного или чужого participant credential, admin JWT
и неизвестной сессии возвращается `401`; участнику своей сессии без роли CFO —
`403`; вне активного первого акта или без сохранённого состояния — `409`.
Ошибки тела дают безопасный `422`, ошибки БД — санитизированный `503`.

`POST /sessions/{session_id}/acts/1/pnl/preview` также доступен: его контракт
с готовым числом клиентов, рекламным бюджетом и ФОТ маркетинга описан выше.

## Подтверждение решений и итог первого акта

Участник восстанавливает экран по `GET /sessions/{session_id}/state` со своим
Bearer. Ответ включает фазу, роль, принадлежность к капитану, занятые роли,
версию, доступные действия и снимок первого акта. Фазы идут от `lobby` через
`preparation` и `act_one` к `act_one_finance`, затем к `act_one_completed` или `act_one_bankrupt`. Версия равна 0 до старта
акта и увеличивается с каждым изменением в акте. После закрытия возвращается
сохранённый итог.

Игровые действия отправляются через
`POST /sessions/{session_id}/acts/1/commands`. Для нового действия передайте
новый UUID в `command_id` и версию последнего снимка в `expected_version`.
При потере ответа повторите исходное тело с тем же UUID. Сервер вернёт
сохранённый ответ. Если версия устарела, API отвечает `409` с кодом
`stale_version`. Заново получите снимок перед новым действием.

| Действие | Кто выполняет | Дополнительные поля |
| --- | --- | --- |
| `upgrade_hiring` | Пипл-менеджер | — |
| `apply_metric_bonus` | Капитан | — |
| `confirm_marketing` | CMO | `hire_seo` и `advertising_clients` |
| `prepare_finances` | CFO после подтверждения маркетинга | — |
| `take_loan` | CFO в финансовой фазе | — |
| `repay_loan` | CFO в финансовой фазе | `loan_id`, обязательный boolean `use_interest_free_bonus` |
| `close_act` | CFO в финансовой фазе | — |
| `upgrade_strategy` | People для репутации, CTO для процессов и инфраструктуры, CMO для рекламы | `track` |
| `hire_development` | People | `grade` |
| `replace_development` | People | `team_id`, `grade` |
| `dismiss_development` | People | `team_id` |
| `set_marketing_team` | CMO | `direction` (`seo` или `advertising`), `grade` или `null` для увольнения |
| `assign_development` | CTO | `team_id`, `target` — код метрики, `infrastructure` или `null` |
| `run_experiment` | CTO | `team_id` |
| `use_experiment_bonus` | Капитан с карточкой 7 | `team_id` |
| `use_infrastructure_bonus` | Капитан с карточкой 8 | — |

`GET /sessions/{session_id}/state` возвращает `strategies`, `development_teams`,
`marketing_roster` и `marketing_hire_costs`. В `strategies` видны уровень,
эффекты, цена и доступность следующей ступени. Для `upgrade_strategy` поле
`track` принимает `reputation`, `process`, `advertising` или `infrastructure`.
Действие `upgrade_hiring` последовательно повышает стратегию найма. При замене
команды разработки её UUID сохраняется. ФОТ рассчитывается по сохранённым
грейдам. Повышение вместимости открывает место для отдельного найма.

Для текущей реализации лимит найма относится к разработке, а у маркетинга по
одному месту в каждом направлении. Лимиты репутации проверяются внутри каждого
из двух составов. За найм и замену разработки применяется ФОТ соответствующего
грейда. Отдельный тариф в очках для команды разработки в правилах отсутствует.
Замена маркетинговой команды оплачивается по тарифу нового грейда. Увольнение
не возвращает очки. Для Middle и Senior в рекламе требуется инфраструктура
2 и 3 соответственно. Бонусы стратегии найма привязаны к уровням 5, 7 и 9,
верхние ступени процессов с уровня 4 требуют найм 6, лимиты рекламы от 2700
требуют Senior в маркетинге. Инфраструктура покупается в актах 1–6 по таблице.
Бонусы очков будущего акта и права перемещения возвращаются в снимке для
механик перехода и назначения команд.

Например, CMO со своим токеном и текущей версией 1 отправляет:

```json
{
  "command_id": "ca2837df-1c85-4ceb-a50a-8a3d2f1fd5d3",
  "expected_version": 1,
  "action": "confirm_marketing",
  "hire_seo": true,
  "advertising_clients": 750
}
```

Это совместимый сценарий, в котором можно нанять по одной Junior-команде SEO и рекламы. SEO стоит
20 очков, реклама — 40. Рекламный объём задаётся от 0 до 750. Значение `null`
означает отсутствие рекламной команды. При выборе рекламы сервер сам делает
и сохраняет бросок d20. Для акта без маркетинговых команд CMO подтверждает
`hire_seo: false` и `advertising_clients: null`. При отдельной покупке через
`set_marketing_team` CMO отправляет `confirm_marketing` с объёмом
`advertising_clients` без `hire_seo`. Сервер использует сохранённые команды,
проверяет текущий лимит рекламы и фиксирует бросок. Повторной оплаты команд нет.
После подтверждения состав маркетинга зафиксирован. `marketing_actual` в снимке
показывает трафик SEO, рекламный объём, затраты на привлечение и ФОТ по
сохранённым командам и серверному броску. CFO закрывает акт по той же кампании.

### Назначения, эксперименты и техдолг

CTO назначает команду разработки по стабильному UUID. У команды одно
назначение, у продуктовой метрики одна команда. Перемещение между метриками
проверяется по стратегии найма, даже если игрок сначала снимает команду.
Назначение на инфраструктуру доступно начиная с уровня 1. На уровне 2
требуется Middle или Senior, на уровне 3 — Senior. Каждое новое назначение
на инфраструктуру стоит столько же, сколько её текущая ступень в этом акте.
Смена назначения или состава команды после её первого эксперимента закрыта.

Пороги успеха d12 — 10 для Junior, 8 для Middle и 6 для Senior. Успех даёт
один шаг метрики. На позиции 20 сервер отклоняет эксперимент до броска.
Квота считается по команде и грейду. Карточка 7 даёт один бросок сверх
обычной квоты, карточка 8 добавляет два балла инфраструктуры. Капитан может
применить их в активном акте. Итог и история бросков доступны после обновления
снимка. Повтор команды с прежним UUID возвращает сохранённый ответ.

В `development_work` доступны назначения и броски. `technical_debt` показывает
базовую инфраструктуру, вклады команд, бонус, образование и перенос долга.
В этой версии долг создают команды вне инфраструктуры, включая неназначенные.
Инфраструктура считается за текущий акт, весь долг переносится дальше.
Превышения на 4, 6 и 8 показывают уровни риска. Поле `risk_check_due` отмечает
акты 4 и 6. Разыгрывание карт риска входит в IPO-070. При закрытии расчёт
техдолга фиксируется вместе с финансовым итогом.
Общий расчёт читает сумму долга из сохранённого итога предыдущего акта.
Запуск второго акта относится к IPO-069. В API сейчас закрывается первый акт.

CFO отправляет `prepare_finances` после решения CMO. Сервер сохраняет операционные
входы и разбивку в `finance.pnl`. С этого момента команды покупки и изменения метрик закрыты.
В `finance` доступны суммы до и после финансирования, поступления, выплаты и список кредитов.
Один кредит приносит 250 $, за акт доступны две выдачи. Срок — до закрытия следующего акта.
Полная выплата стоит 300 $, одно применение карточки №10 снижает её до 250 $.
Для выплаты нужен достаточный остаток. При закрытии финансов CFO отправляет `close_act`.
Отрицательный конечный остаток приводит к банкротству, нулевой допускает обычное завершение.
Новые результаты содержат четыре вклада в `valuation`, сумму очков и стоимость в долларах.
После завершения `GET /sessions/{session_id}/acts/1/result` доступен всем
участникам стола. В нём есть платящие клиенты, выручка, статьи расходов,
финансовый результат и итоговый баланс. Денежные значения передаются строками.
На экране результата используйте `result.balance_at_end` и
`result.clients_at_end`. Вложенный `act` сохраняет расчётные входы сессии.
При исходных метриках и рекламном броске 11 из примера итог составляет
85 платящих клиентов, 193,80 $ выручки и 509,30 $ на балансе.

Подписка `/sessions/{session_id}/lobby/ws` сообщает об изменении сессии после
фиксации. На каждое сообщение фронтенд обновляет `GET /sessions/{session_id}/state`.
При повторном подключении запросите свежий билет и повторно прочитайте снимок.
Поля сообщений лобби сохраняют прежний формат.

Миграция `0008_act_history` сохраняет старые строки как акт 1. Откат на
предыдущую схему останавливается, если уже сохранён результат, подтверждён
маркетинг, приняты команды с сохранёнными ответами или появились строки
следующих актов. Для возврата к прежней
сборке с такими данными понадобится резервная копия прежней схемы.
Миграция `0009_strategy_tracks` добавляет уровни и составы. Старые команды
разработки получают стабильные идентификаторы при чтении, а ранее
подтверждённый маркетинг читается как набор Junior-команд.
Миграция `0010_development_work` добавляет журнал назначений и экспериментов.
Откат защищает записанные журналы. Существующие партии получают пустой журнал
до первого действия с ним.

Миграция `0012_loan_ledger` добавляет таблицу `loans`. Остановите запись
команд, сделайте резервную копию, выполните из `backend` команду
`alembic upgrade head` с настроенным `DATABASE_URL` и запустите приложение.
Существующие акты и их результаты сохраняются, реестр изначально пуст.
Для пустого реестра возможен `alembic downgrade 0011_finance_snapshot`.
Любая выдача, включая уже погашенную, блокирует откат этой миграции.
Если требуется возврат к предыдущей системе после выдачи, восстановите
предмиграционную копию в отдельной базе и сверьте последующие операции.

В финансовой фазе CFO может выполнить `take_loan` с обычным конвертом
команды. Каждая из двух выдач за акт прибавляет 250 к
`finance.balance_after_financing`, срок погашения — до конца следующего акта.
В `finance.loans` перечислены открытые обязательства и кредиты с операциями
текущего акта. `finance.remaining_issues` считает оставшиеся выдачи.
После второй выдачи новая команда получает `409 loan_limit_reached`.

Сквозная проверка на отдельной PostgreSQL:

```powershell
python -m pytest tests/test_first_act_completion.py -q
```

## Сквозная проверка API первого акта

`tests/test_act_one_end_to_end.py` проверяет пять сценариев стартового бонуса.

- Бросок 1 начисляет 10 очков действий.
- Бросок 9 добавляет 10 стартовых клиентов.
- Бросок 7 сохраняет отложенное право на эксперимент.
- Бросок 5 даёт карточку среднего чека. Повтор активации сохраняет один шаг,
  а P&L preview отражает изменение выручки с 103,74 до 106,47.
- Бросок 6 даёт карточку конверсии. После одного шага маркетинговый прогноз
  меняется с 85 до 91 платящего и со 193,80 до 207,48 выручки.

Тесты создают две сессии через публичный HTTP API, запускают подготовку,
назначают капитанов и распределяют роли. Первые три сценария также проверяют
покупку people, P&L preview по примеру Excel (результат −140,86 и прогнозный
баланс 534,14), права доступа и восстановление личности по credential.

На две сессии приходится ровно два броска; повторы и reconnect их не добавляют.
Покупка списывает 30 AP один раз и меняет только уровень/вместимость, оставляя
две junior-команды. Preview сохраняет баланс 675.00 и фазу act_one. После
действий первой сессии снимок второй остаётся прежним. Игровые ответы проверяются
на отсутствие credential/digest; сохранённые состояния, роли и участники
сверяются независимым чтением через новый engine после закрытия HTTP-клиентов.
Тест не записывает и не инициализирует состояние напрямую в БД.

Из `backend` с подготовленной выделенной пустой PostgreSQL:

```powershell
python -m pytest tests/test_act_one_end_to_end.py -q
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

При запуске файла ожидается `5 passed`. Тесты используют PostgreSQL и отдельные
HTTP TestClient для участников и администратора. Маркетинговый тест покрывает
клиентскую формулу и изменение прогноза после активации карточки.
Сохранённый итог и браузерный сценарий проверяются отдельно от этих тестов.
