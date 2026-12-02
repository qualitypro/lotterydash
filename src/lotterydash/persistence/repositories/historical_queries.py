from __future__ import annotations
from ..historical_models import HistoricalDrawQuery, HistoricalDrawRecord, HistoricalDrawPage
from ..historical_query_filters import HistoricalSearchQuery, CombinationMode
from .historical_results import PostgresHistoricalResultsRepository

class PostgresHistoricalQueryRepository(PostgresHistoricalResultsRepository):
    def get_current_result(self, draw_id: int) -> HistoricalDrawRecord | None:
        if type(draw_id) is not int or not 1 <= draw_id <= 2**63-1:
            raise ValueError("Invalid draw ID")
        with self.database.transaction() as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            row = connection.execute("SELECT revision_id FROM lottery.current_draw_results WHERE draw_id=%s", (draw_id,)).fetchone()
            if row is None:
                return None
            return HistoricalDrawRecord(self._get_draw(connection, draw_id), self._get_revision(connection, row['revision_id']))

    def list_current_results(self, query: HistoricalDrawQuery) -> HistoricalDrawPage:
        return self.search_current_results(HistoricalSearchQuery(query))

    def search_current_results(self, query: HistoricalSearchQuery) -> HistoricalDrawPage:
        if not isinstance(query, HistoricalSearchQuery):
            raise TypeError("Invalid search query")
        q = query.base
        clauses = ["c.game_id=%s"]
        args = [q.game_id]
        for value, predicate in ((q.date_from,"c.draw_date >= %s"),(q.date_until,"c.draw_date <= %s"),(q.month,"EXTRACT(MONTH FROM c.draw_date)=%s"),(q.day,"EXTRACT(DAY FROM c.draw_date)=%s")):
            if value is not None:
                clauses.append(predicate); args.append(value)
        if q.draw_periods:
            clauses.append("c.draw_period=ANY(%s::text[])"); args.append(list(q.draw_periods))
        if q.verification_statuses:
            clauses.append("c.verification_status=ANY(%s::text[])"); args.append([v.value for v in q.verification_statuses])
        for f in query.combinations:
            order = "position" if f.mode is CombinationMode.EXACT else "number_value"
            clauses.append("(SELECT array_agg(number_value ORDER BY " + order + ") FROM lottery.draw_numbers WHERE revision_id=c.revision_id AND pool_code=%s)=%s::smallint[]")
            args.extend((f.pool_code,list(f.values if f.mode is CombinationMode.EXACT else sorted(f.values))))
        for f in query.numbers:
            predicate = "EXISTS (SELECT 1 FROM lottery.draw_numbers WHERE revision_id=c.revision_id AND pool_code=%s AND number_value=%s"
            args.extend((f.pool_code,f.value))
            if f.position is not None:
                predicate += " AND position=%s"; args.append(f.position)
            clauses.append(predicate+")")
        where = " FROM lottery.current_draw_results c WHERE " + " AND ".join(clauses)
        with self.database.transaction() as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            total = connection.execute("SELECT count(*) AS total"+where,args).fetchone()['total']
            rows = connection.execute("SELECT c.draw_id,c.revision_id"+where+" ORDER BY c.draw_date DESC,c.period_order DESC,c.draw_id DESC LIMIT %s OFFSET %s",[*args,q.limit,q.offset]).fetchall()
            records = tuple(HistoricalDrawRecord(self._get_draw(connection,r['draw_id']),self._get_revision(connection,r['revision_id'])) for r in rows)
            return HistoricalDrawPage(records,total,q.limit,q.offset)
