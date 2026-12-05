"""Live SEC sample focused on smaller clinical-stage biotech/device issuers.

Run with V36_LIVE_SEC=1. The sample intentionally includes SeaStar Medical,
which tests a small issuer with a device-led business and potentially less
standardized financial disclosures. This is a technical coverage test only.
"""
import os
import unittest

from v36.sec_client import SecEdgarClient


SMALL_ISSUERS = {
    "SeaStar Medical": "1831868",
    "Black Diamond Therapeutics": "1701541",
    "Candel Therapeutics": "1841387",
    "Disc Medicine": "1816736",
}


@unittest.skipUnless(os.getenv("V36_LIVE_SEC") == "1", "set V36_LIVE_SEC=1 for live SEC checks")
class LiveSmallBiotechSecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        user_agent = os.getenv("SEC_USER_AGENT", "V36 Biotech Research Scanner superlauge99@gmail.com")
        cls.client = SecEdgarClient(user_agent, timeout=40, max_retries=2,
                                    min_interval_seconds=0.2)

    def test_small_issuer_companyfacts_coverage(self):
        from v36.sec_financials import extract_financial_snapshot, assess_snapshot_freshness

        extracted = 0
        gaps = []
        for name, cik in SMALL_ISSUERS.items():
            payload = self.client.companyfacts(cik)
            self.assertEqual(str(payload.get("cik", "")).zfill(10), cik.zfill(10),
                             f"CIK identity mismatch for {name}")
            facts = payload.get("facts")
            self.assertIsInstance(facts, dict, f"Missing Company Facts for {name}")
            submissions = self.client.submissions(cik)
            latest_filing = self.client.latest_periodic_filing_record(submissions)
            primary_document = self.client.filing_document(cik, latest_filing)
            self.assertTrue(primary_document.strip(), f"Empty primary filing for {name}")
            from v36.warrant_table import extract_warrant_balance_table
            warrant_table = None
            try:
                # Infer both period labels from the issuer's own table headers.
                warrant_table = extract_warrant_balance_table(
                    primary_document,
                    current_period=None,
                    prior_period=None,
                )
                for warrant_row in warrant_table.rows:
                    print(
                        f"V36_WARRANT_BALANCE {name} label={warrant_row.label!r} "
                        f"current={warrant_row.current_quantity} "
                        f"prior={warrant_row.prior_quantity} "
                        f"periods={warrant_row.current_period}->{warrant_row.prior_period}"
                    )
                print(
                    f"V36_WARRANT_TABLE_VALIDATION {name} "
                    f"periods={warrant_table.current_period}->{warrant_table.prior_period} "
                    f"checks={warrant_table.arithmetic_checks} status={warrant_table.status}"
                )
                if name == "SeaStar Medical":
                    grand_total = warrant_table.grand_total
                    self.assertIsNotNone(grand_total)
                    self.assertEqual(grand_total.current_quantity, 2_699_924)
                    self.assertEqual(grand_total.prior_quantity, 2_699_924)
                    self.assertEqual(warrant_table.arithmetic_checks, ())
            except LookupError as exc:
                print(f"V36_WARRANT_TABLE_GAP {name}: {exc}")
                if name == "SeaStar Medical":
                    raise

            # Compare the latest and immediately preceding periodic filing when
            # both contain a parseable two-period warrant balance table.
            if warrant_table is not None:
                prior_record = next(
                    (
                        item for item in self.client.periodic_filing_records(submissions)
                        if item["accession"] != latest_filing["accession"]
                        and item["form"] == "10-Q"
                    ),
                    None,
                )
                if prior_record:
                    from v36.warrant_history import compare_warrant_tables
                    try:
                        prior_html = self.client.filing_document(cik, prior_record)
                        prior_warrant_table = extract_warrant_balance_table(
                            prior_html,
                            current_period=None,
                            prior_period=None,
                        )
                        comparison = compare_warrant_tables(prior_warrant_table, warrant_table)
                        for change in comparison.changes:
                            print(
                                f"V36_WARRANT_HISTORY {name} label={change.label!r} "
                                f"prior={change.prior_quantity} current={change.current_quantity} "
                                f"change={change.absolute_change} "
                                f"pct={change.percentage_change} status={change.status}"
                            )
                        print(
                            f"V36_WARRANT_HISTORY_SUMMARY {name} "
                            f"prior_period={comparison.prior_period} "
                            f"current_period={comparison.current_period} "
                            f"unmatched_prior={comparison.unmatched_prior_labels} "
                            f"unmatched_current={comparison.unmatched_current_labels} "
                            f"status={comparison.status}"
                        )
                    except LookupError as exc:
                        print(f"V36_WARRANT_HISTORY_GAP {name}: {exc}")
            from v36.warrant_events import find_warrant_event_candidates
            latest_filing_url = self.client.filing_document_url(
                cik, latest_filing["accession"], latest_filing["primary_document"]
            )
            warrant_events = find_warrant_event_candidates(
                primary_document, source_url=latest_filing_url
            )
            for event in warrant_events:
                print(
                    f"V36_WARRANT_EVENT_CANDIDATE {name} "
                    f"event={event.event_type} phrase={event.matched_phrase!r} "
                    f"quantity={event.quantity_text!r} polarity={event.polarity} "
                    f"status={event.status} source={event.source_url} "
                    f"excerpt={event.excerpt!r}"
                )
            print(
                f"V36_WARRANT_EVENT_SUMMARY {name} "
                f"candidate_count={len(warrant_events)} "
                f"event_types={sorted({event.event_type for event in warrant_events})} "
                f"polarities={sorted({event.polarity for event in warrant_events})} "
                f"status=REVIEW_REQUIRED_NOT_ROLLFORWARD_INPUT"
            )
            if name == "SeaStar Medical":
                from v36.warrant_transaction_terms import extract_warrant_transaction_terms
                transaction_terms = extract_warrant_transaction_terms(
                    primary_document,
                    source_url=latest_filing_url,
                )
                print(
                    f"V36_WARRANT_TRANSACTION_TERMS {name} "
                    f"date={transaction_terms.event_date} "
                    f"prior_exercised={transaction_terms.prior_warrants_exercised} "
                    f"prior_exercise_price={transaction_terms.prior_exercise_price} "
                    f"gross_proceeds={transaction_terms.gross_proceeds} "
                    f"series_a_shares={transaction_terms.series_a_warrant_shares} "
                    f"series_b_shares={transaction_terms.series_b_warrant_shares} "
                    f"new_exercise_price={transaction_terms.new_warrant_exercise_price} "
                    f"series_a_term={transaction_terms.series_a_term!r} "
                    f"series_b_term={transaction_terms.series_b_term!r} "
                    f"pa_shares={transaction_terms.placement_agent_warrant_shares} "
                    f"pa_exercise_price={transaction_terms.placement_agent_exercise_price} "
                    f"pa_term={transaction_terms.placement_agent_term!r} "
                    f"status={transaction_terms.status}"
                )
                self.assertEqual(transaction_terms.prior_warrants_exercised, "854,002")
                self.assertEqual(transaction_terms.series_a_warrant_shares, "854,002")
                self.assertEqual(transaction_terms.series_b_warrant_shares, "854,002")
                self.assertEqual(transaction_terms.placement_agent_warrant_shares, "59,780")
            inline_fact_markers = primary_document.lower().count("<ix:nonfraction")
            from v36.inline_xbrl import parse_inline_xbrl
            inline_doc = parse_inline_xbrl(primary_document)
            self.assertGreater(len(inline_doc.facts), 0, f"No Inline XBRL facts parsed for {name}")
            from v36.dilution_events import find_financing_language_candidates
            from v36.financing_terms import extract_financing_term_clues
            candidates = find_financing_language_candidates(primary_document)
            term_clues = extract_financing_term_clues(primary_document)
            for clue in term_clues:
                print(
                    f"V36_FINANCING_TERM_CLUE {name} filing_date={latest_filing['filing_date']} "
                    f"category={clue.category} anchor={clue.anchor!r} "
                    f"amount={clue.amount_text!r} lifecycle={clue.lifecycle_clues} "
                    f"status={clue.status}"
                )
            event_url = self.client.filing_document_url(
                cik, latest_filing["accession"], latest_filing["primary_document"]
            )
            for candidate in candidates:
                print(
                    f"V36_FINANCING_LANGUAGE_CANDIDATE {name} "
                    f"filing_date={latest_filing['filing_date']} "
                    f"category={candidate.category} term={candidate.matched_term!r} "
                    f"source={event_url} excerpt={candidate.excerpt!r}"
                )
            print(
                f"V36_FINANCING_LANGUAGE_SUMMARY {name} "
                f"candidate_count={len(candidates)} "
                f"categories={sorted({item.category for item in candidates})} "
                f"status=REVIEW_REQUIRED_NOT_VERIFIED"
            )
            from v36.inline_financials import select_cash_and_operating_flow
            from v36.inline_shares import select_shares_outstanding
            try:
                shares = select_shares_outstanding(
                    inline_doc, latest_filing["filing_date"], expected_cik=cik
                )
                print(
                    f"V36_INLINE_SHARES_OUTSTANDING {name} shares={shares.shares} "
                    f"fact_date={shares.fact_date} status={shares.status} "
                    f"warnings={shares.warnings}"
                )
            except LookupError as exc:
                shares = None
                print(f"V36_INLINE_SHARES_GAP {name} filing_date={latest_filing['filing_date']}: {exc}")
            # Compare the latest and previous periodic filing when both contain
            # a valid basic-share fact. A delta is observed, never attributed.
            if shares is not None:
                from v36.share_history import compare_share_counts
                filing_records = self.client.periodic_filing_records(submissions)
                previous_filing = next(
                    (item for item in filing_records if item["accession"] != latest_filing["accession"]),
                    None,
                )
                if previous_filing:
                    try:
                        previous_html = self.client.filing_document(cik, previous_filing)
                        previous_doc = parse_inline_xbrl(previous_html)
                        previous_shares = select_shares_outstanding(
                            previous_doc, previous_filing["filing_date"], expected_cik=cik
                        )
                        change = compare_share_counts(previous_shares, shares)
                        print(
                            f"V36_SHARE_COUNT_HISTORY {name} "
                            f"previous={change.previous_shares} current={change.current_shares} "
                            f"change={change.absolute_change} pct={change.percentage_change:.2f}% "
                            f"dates={change.previous_fact_date}->{change.current_fact_date} "
                            f"status={change.status}"
                        )
                    except (LookupError, ValueError) as exc:
                        print(f"V36_SHARE_HISTORY_GAP {name}: {exc}")
            # The selector resolves same-context duplicate facts by reported precision.
            try:
                selected = select_cash_and_operating_flow(inline_doc, latest_filing["report_date"])
            except LookupError as exc:
                print(f"V36_INLINE_SELECTION_GAP {name} report_date={latest_filing['report_date']}: {exc}")
                print("V36_INLINE_CASH_METADATA " + name + " " + repr([
                    (f.name, f.value, f.unit_ref, f.context_ref, f.decimals, f.scale, f.format)
                    for f in inline_doc.facts if f.is_numeric and "cash" in f.name.lower()
                    and inline_doc.contexts.get(f.context_ref)
                    and inline_doc.contexts[f.context_ref].instant == latest_filing["report_date"]
                ]))
                raise
            self.assertGreater(selected.cash_value, 0, f"Non-positive unrestricted cash for {name}")
            self.assertLess(selected.operating_cash_flow_value, 0,
                            f"Expected operating cash burn for clinical-stage sample {name}")
            self.assertIn(selected.operating_period_months, {3, 6, 9, 12})
            print(
                f"V36_INLINE_SELECTED_FINANCIALS {name} "
                f"cash={selected.cash_value} currency={selected.cash_currency} "
                f"cash_concept={selected.cash_concept} "
                f"restricted_cash={selected.restricted_cash_value} "
                f"ocf={selected.operating_cash_flow_value} "
                f"ocf_concept={selected.operating_cash_flow_concept} "
                f"period_months={selected.operating_period_months} "
                f"historical_runway_months={selected.estimated_runway_months} "
                f"runway_status={selected.runway_status} "
                f"status={selected.status} warnings={selected.warnings}"
            )
            cash_candidates = [fact for fact in inline_doc.facts if fact.is_numeric and any(token in fact.name.lower() for token in ("cash", "cashequivalent"))]
            flow_candidates = [fact for fact in inline_doc.facts if fact.is_numeric and any(token in fact.name.lower() for token in ("operatingactivities", "operatingcashflow"))]
            cash_contexts = {ref: inline_doc.contexts.get(ref) for ref in {fact.context_ref for fact in cash_candidates}}
            flow_contexts = {ref: inline_doc.contexts.get(ref) for ref in {fact.context_ref for fact in flow_candidates}}
            print("V36_INLINE_CASH_FACTS " + name + " " + repr([
                (fact.name, fact.value, fact.unit_ref, cash_contexts.get(fact.context_ref))
                for fact in cash_candidates[:12]
            ]))
            print("V36_INLINE_OCF_FACTS " + name + " " + repr([
                (fact.name, fact.value, fact.unit_ref, flow_contexts.get(fact.context_ref))
                for fact in flow_candidates[:8]
            ]))
            print(
                f"V36_LATEST_FILING_DOCUMENT {name} form={latest_filing['form']} "
                f"filed={latest_filing['filing_date']} report_date={latest_filing.get('report_date')} "
                f"document={latest_filing['primary_document']} bytes={len(primary_document.encode('utf-8'))} "
                f"inline_nonfraction_markers={inline_fact_markers} parsed_facts={len(inline_doc.facts)} "
                f"cash_candidates={len(cash_candidates)} operating_flow_candidates={len(flow_candidates)}"
            )
            try:
                snapshot = extract_financial_snapshot(payload)
            except LookupError as exc:
                gaps.append((name, str(exc)))
                print(f"V36_SMALL_ISSUER_GAP {name}: {exc}")
                continue

            self.assertEqual(snapshot.cik, cik.zfill(10))
            self.assertEqual(snapshot.currency, "USD")
            self.assertIn(snapshot.cash.form, {"10-Q", "10-K", "20-F", "40-F"})
            self.assertEqual(snapshot.cash.accession, snapshot.operating_cash_flow.accession)
            self.assertEqual(snapshot.cash.period_end, snapshot.operating_cash_flow.period_end)
            extracted += 1
            freshness = assess_snapshot_freshness(snapshot, submissions)
            print(
                f"V36_SMALL_ISSUER_EXTRACTED {name} CIK={cik} "
                f"freshness={freshness['status']} "
                f"latest_periodic_filing={freshness.get('latest_periodic_filing_date')} "
                f"extracted_filed={snapshot.cash.filing_date} "
                f"form={snapshot.cash.form} period_end={snapshot.cash.period_end} "
                f"cash={snapshot.cash.value} cash_concept={snapshot.cash.concept} "
                f"ocf={snapshot.operating_cash_flow.value} "
                f"ocf_concept={snapshot.operating_cash_flow.concept}"
            )

        print(f"V36_SMALL_ISSUER_COVERAGE fetched={len(SMALL_ISSUERS)}/"
              f"{len(SMALL_ISSUERS)} extracted={extracted}/{len(SMALL_ISSUERS)} "
              f"gaps={len(gaps)}")
        self.assertEqual(extracted + len(gaps), len(SMALL_ISSUERS))


if __name__ == "__main__":
    unittest.main()
