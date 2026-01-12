# InfoSearch

Система поиска по индексированным документам.

## Сборка

1. **Токенизатор:**
   ```bash
   g++ tokenizer.cpp -o tokenizer -lsqlite3
   ```

2. **Индексатор:**
   ```bash
   g++ indexer.cpp -o indexer -lsqlite3
   ```

3. **Поисковик:**
   ```bash
   g++ searcher.cpp -o searcher
   ```

## Запуск

1. **Сбор данных:**
   ```bash
   python3 robot.py config_fast.yaml
   ```

2. **Построение индекса**  создает `index.bin`:
   ```bash
   ./indexer
   ```

3. **Запуск веб-сервера:**
   ```bash
   python3 server.py
   ```
   Открыть в браузере: http://localhost:8080

## Поиск

```bash

./searcher "насекоме && птица"
```

## Пример работы

![Результат поиска](результат.png)

