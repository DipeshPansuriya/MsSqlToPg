"""The dialect for reading PostgreSQL that this tool has already generated.

sqlglot's stock postgres dialect reads `@x` as the absolute-value operator
(`ABS(x)`). In converted SQL `@x` is always a Dapper parameter, so read it as
one. `@>` and `<@` are separate tokens and are not affected.
"""

from sqlglot.dialects.postgres import Postgres
from sqlglot.tokens import TokenType


class DapperPostgres(Postgres):
    class Tokenizer(Postgres.Tokenizer):
        SINGLE_TOKENS = {**Postgres.Tokenizer.SINGLE_TOKENS, "@": TokenType.PARAMETER}
