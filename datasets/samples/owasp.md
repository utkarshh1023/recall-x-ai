# Web application vulnerabilities summary

SQL injection happens when user input is concatenated into a query; parameterized queries prevent it. Cross-site scripting runs attacker code in the victim's browser, so encode output and set a Content Security Policy. Broken access control is the most common finding: check ownership on the server for every object. Server-side request forgery abuses features that fetch URLs, so block private address ranges.
