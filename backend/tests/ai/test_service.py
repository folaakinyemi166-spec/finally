"""Tests for chat orchestration: context building, action execution, persistence."""

from app.ai.service import process_chat
from app.db.init import DEFAULT_CASH_BALANCE


class TestProcessChatNoActions:
    async def test_plain_message_returns_message_with_no_actions(
        self, conn, price_cache, market_source
    ):
        result = await process_chat(conn, price_cache, market_source, "what's my P&L?")
        assert result.trades == []
        assert result.watchlist_changes == []
        assert result.message

    async def test_persists_user_and_assistant_messages(self, conn, price_cache, market_source):
        await process_chat(conn, price_cache, market_source, "hello")
        rows = conn.execute(
            "SELECT role, content FROM chat_messages ORDER BY created_at"
        ).fetchall()
        assert [r["role"] for r in rows] == ["user", "assistant"]
        assert rows[0]["content"] == "hello"


class TestProcessChatTrades:
    async def test_valid_buy_trade_executes_and_debits_cash(self, conn, price_cache, market_source):
        result = await process_chat(conn, price_cache, market_source, "buy 10 AAPL")
        assert len(result.trades) == 1
        trade = result.trades[0]
        assert trade.ticker == "AAPL"
        assert trade.side == "buy"
        assert trade.price == 100.0
        assert trade.error is None

        cash = conn.execute(
            "SELECT cash_balance FROM users_profile WHERE id = 'default'"
        ).fetchone()["cash_balance"]
        assert cash == DEFAULT_CASH_BALANCE - 1000.0

    async def test_insufficient_cash_surfaces_as_error_string_not_exception(
        self, conn, price_cache, market_source
    ):
        result = await process_chat(conn, price_cache, market_source, "buy 1000000 AAPL")
        assert len(result.trades) == 1
        assert result.trades[0].error is not None
        assert "Insufficient" in result.trades[0].error

        # No cash was actually debited.
        cash = conn.execute(
            "SELECT cash_balance FROM users_profile WHERE id = 'default'"
        ).fetchone()["cash_balance"]
        assert cash == DEFAULT_CASH_BALANCE

    async def test_unknown_ticker_surfaces_as_error_string(self, conn, price_cache, market_source):
        result = await process_chat(conn, price_cache, market_source, "buy 1 ZZZZ")
        assert result.trades[0].error is not None

    async def test_sell_without_position_surfaces_as_error_string(
        self, conn, price_cache, market_source
    ):
        result = await process_chat(conn, price_cache, market_source, "sell 1 AAPL")
        assert result.trades[0].error is not None


class TestProcessChatWatchlist:
    async def test_add_ticker_persists_to_watchlist(self, conn, price_cache, market_source):
        result = await process_chat(conn, price_cache, market_source, "add PYPL to my watchlist")
        assert result.watchlist_changes[0].ticker == "PYPL"
        assert result.watchlist_changes[0].error is None

        row = conn.execute(
            "SELECT ticker FROM watchlist WHERE user_id = 'default' AND ticker = 'PYPL'"
        ).fetchone()
        assert row is not None

    async def test_add_ticker_syncs_market_source(self, conn, price_cache, market_source):
        await process_chat(conn, price_cache, market_source, "add PYPL to my watchlist")
        assert market_source.added == ["PYPL"]

    async def test_remove_ticker_deletes_from_watchlist(self, conn, price_cache, market_source):
        await process_chat(conn, price_cache, market_source, "add PYPL to my watchlist")
        await process_chat(conn, price_cache, market_source, "remove PYPL from my watchlist")

        row = conn.execute(
            "SELECT ticker FROM watchlist WHERE user_id = 'default' AND ticker = 'PYPL'"
        ).fetchone()
        assert row is None

    async def test_remove_ticker_syncs_market_source(self, conn, price_cache, market_source):
        await process_chat(conn, price_cache, market_source, "add PYPL to my watchlist")
        await process_chat(conn, price_cache, market_source, "remove PYPL from my watchlist")
        assert market_source.removed == ["PYPL"]


class TestChatHistoryContext:
    async def test_second_call_includes_prior_exchange_in_history(
        self, conn, price_cache, market_source, monkeypatch
    ):
        captured = {}
        from app.ai import service as service_module

        original = service_module.call_llm

        def _spy(messages, user_message):
            captured["messages"] = messages
            return original(messages, user_message)

        monkeypatch.setattr(service_module, "call_llm", _spy)

        await process_chat(conn, price_cache, market_source, "hello")
        await process_chat(conn, price_cache, market_source, "hello again")

        # The second call's message list should include the first turn's history.
        contents = [m["content"] for m in captured["messages"]]
        assert any("hello" == c for c in contents)
