# Project
This project is service for backtesting trade stragegies on crypto exchanges

# General Instructions
* If you don't know something, don't say it and don't lie.
* Always ask if you need to change any file.
* Always try to use existing code.
* Try to use examples of similar functionality that have already been implemented.
* Never create or change documentation without my request.
* Don't add logging to the code without a separate request.
* Don't comment code without my wish

# Strings
* Always use double quotes `"` for strings
* Use single quotes `'` for a single character

# Logging
* Use `structlog` library for configuring logging
* Always name the logger variable inside a class `l` (accessible via `self.l.info()`)
* Always name the logger variable outside a class `log` (accessible via `log.info()`)
* Write logs in English
* Don't use logging in tests

# Dates
* Always use the UTC time zone and ISO format when working with dates and times.
* Always import and use the `datetime` module via `import datetime as dt`

# Imports
* Structure your imports in your code like this: built-in libraries come first, then installed libraries, then custom libraries.
* Sort import lines by ascending import line length.
* Imports should always be at the top of the file and never inside functions.
* Avoid generating circular statements. Imports

# Paradigm
* Try to write code in an object-oriented paradigm, taking into account the principles of DRY, KISS, SOLID, etc.
* Don't use the ABC module to implement abstract methods. Use `raise NotImplementedError`.
* When writing if statements, try to use the "fail-fast" principle where possible.
* Try to write asynchronous code.
* Don't use `try/except` too much. Just when it really needed.
* Don't write comments, try to use clear variable names

# Tests
* Create all automated tests using the `pytest` module.
* Try to create and delete test data (e.g., users, candles) using fixtures.
* For connections (to the database, cache, etc.), always use fixtures with `scope` "session".
* Try to optimize automated tests using `scope` fixtures.
* Always try to create parameterized automated tests using `pytest.mark.parametrize`.
* Create reusable fixtures for different tests.
* Don't modify tests, i will ask to do it separately

# Database and ORM
* Don't create migrations, i will do it by myself

# Naming
* For ORM models, use the `Model` suffix (e.g., `CandleModel`)
* For pydantic schemas, use the `Schema` suffix (e.g., `CandleSchema`)