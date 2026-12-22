# Copyright 2016-2019 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).


from dateutil.relativedelta import relativedelta
from lxml import etree

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form, freeze_time

from odoo.addons.base.tests.common import BaseCommon


@freeze_time("2024-01-15 12:00:00")
class TestPartnerFinancialRisk(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        (cls.env.ref("base.USD") | cls.env.ref("base.EUR")).active = True
        cls.env.user.group_ids |= cls.env.ref(
            "account_financial_risk.group_account_financial_risk_manager"
        )
        main_company = cls.company
        cls.cr.execute(
            "UPDATE res_company SET currency_id = %s WHERE id = %s",
            [cls.env.ref("base.USD").id, main_company.id],
        )
        cls.account_sale = cls.env["account.account"].create(
            {
                "name": "Sale",
                "code": "XX700",
                "account_type": "income_other",
                "reconcile": True,
            }
        )
        cls.account_customer = cls.env["account.account"].create(
            {
                "name": "Customer",
                "code": "XX430",
                "account_type": "asset_receivable",
                "reconcile": True,
            }
        )
        cls.other_account_customer = cls.env["account.account"].create(
            {
                "name": "Other Account Customer",
                "code": "XX431",
                "account_type": "asset_receivable",
                "reconcile": True,
            }
        )
        cls.partner = cls.env["res.partner"].create(
            {
                "name": "Partner test",
                "customer_rank": 1,
                "property_account_receivable_id": cls.account_customer.id,
                "company_id": cls.account_customer.company_ids[0].id,
            }
        )
        cls.invoice_address = cls.env["res.partner"].create(
            {
                "name": "Partner test invoice",
                "parent_id": cls.partner.id,
                "type": "invoice",
            }
        )
        cls.journal_sale = cls.env["account.journal"].create(
            {
                "name": "Test journal for sale",
                "type": "sale",
                "code": "TSALE",
                "company_id": cls.env.company.id,
            }
        )
        cls.tax = cls.env["account.tax"].create(
            {
                "name": "Tax for sale 10%",
                "type_tax_use": "sale",
                "tax_group_id": cls.env["account.tax.group"]
                .with_company(cls.env.company.id)
                .create({"name": "Tax Group TEST"})
                .id,
                "amount_type": "percent",
                "amount": 10.0,
                "country_id": cls.env.ref("base.us").id,
            }
        )
        cls.invoice = (
            cls.env["account.move"]
            .with_context(default_move_type="out_invoice")
            .create(
                {
                    "partner_id": cls.partner.id,
                    "journal_id": cls.journal_sale.id,
                    "invoice_payment_term_id": False,
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "name": "Test product",
                                "account_id": cls.account_sale.id,
                                "price_unit": 50,
                                "quantity": 10,
                                "tax_ids": [Command.set([cls.tax.id])],
                            },
                        )
                    ],
                }
            )
        )
        cls.env.user.lang = False
        # Use the same "today" reference _max_risk_date_due() itself
        # compares against (context_today(), timezone-aware) rather than
        # the naive Date.today() - with time frozen above this doesn't
        # change which day either resolves to, but it keeps the test
        # exercising the exact same date computation the module uses
        # instead of one that merely happens to agree with it right now.
        cls.today = fields.Date.context_today(cls.env.user)

    def test_invoices(self):
        self.partner.risk_invoice_draft_include = True
        self.assertAlmostEqual(self.partner.risk_invoice_draft, 550.0)
        self.assertAlmostEqual(self.partner.risk_total, 550.0)
        self.invoice._post()
        self.assertAlmostEqual(self.partner.risk_invoice_draft, 0.0)
        line = self.invoice.line_ids.filtered(lambda x: x.debit != 0.0)
        line.date_maturity = "2017-01-01"
        self.partner.risk_invoice_unpaid_include = True
        self.assertAlmostEqual(self.partner.risk_total, 550.0)
        self.partner.credit_limit = 100.0
        self.assertTrue(self.partner.risk_exception)
        self.partner.credit_limit = 1100.0
        self.assertFalse(self.partner.risk_exception)
        self.partner.risk_invoice_unpaid_limit = 499.0
        self.assertTrue(self.partner.risk_exception)
        except_partners = self.partner.search([("risk_exception", "=", True)])
        self.assertIn(self.partner, except_partners)
        invoice2 = self.invoice.copy({"partner_id": self.invoice_address.id})
        self.assertAlmostEqual(self.partner.risk_invoice_draft, 550.0)
        self.assertAlmostEqual(self.partner.risk_invoice_unpaid, 550.0)
        wiz_dic = invoice2.action_post()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(wiz.exception_msg, "Financial risk exceeded.\n")
        self.partner.risk_invoice_unpaid_limit = 0.0
        self.assertFalse(self.partner.risk_exception)
        unrisk_partners = self.partner.search([("risk_exception", "=", False)])
        self.assertIn(self.partner, unrisk_partners)
        self.partner.risk_invoice_open_limit = 300.0
        invoice2.invoice_date_due = self.today
        wiz_dic = invoice2.action_post()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(
            wiz.exception_msg, "This invoice exceeds the open invoices risk.\n"
        )
        self.partner.risk_invoice_open_limit = 0.0
        self.partner.risk_invoice_draft_include = False
        self.partner.risk_invoice_open_include = True
        self.partner.credit_limit = 900.0
        wiz_dic = invoice2.action_post()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(
            wiz.exception_msg, "This invoice exceeds the financial risk.\n"
        )
        self.assertAlmostEqual(self.partner.risk_invoice_open, 0.0)
        wiz.button_continue()
        # HACK: Force the maturity date for not having an error here
        invoice2.line_ids.write({"date_maturity": self.today})
        self.assertAlmostEqual(self.partner.risk_invoice_open, 550.0)
        self.assertTrue(self.partner.risk_allow_edit)

    def test_credit_note_only_risk_is_floored_at_zero(self):
        partner = self.env["res.partner"].create(
            {
                "name": "Partner credit note only",
                "customer_rank": 1,
                "property_account_receivable_id": self.account_customer.id,
                "company_id": self.account_customer.company_ids[0].id,
                "credit_limit": 800.0,
                "risk_invoice_open_include": True,
            }
        )
        credit_note = (
            self.env["account.move"]
            .with_context(default_move_type="out_refund")
            .create(
                {
                    "partner_id": partner.id,
                    "journal_id": self.journal_sale.id,
                    "invoice_payment_term_id": False,
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "name": "Credit note",
                                "account_id": self.account_sale.id,
                                "price_unit": 64.44,
                                "quantity": 1,
                                "tax_ids": [],
                            },
                        )
                    ],
                }
            )
        )
        credit_note._post()
        self.assertAlmostEqual(partner.risk_invoice_open, -64.44)
        self.assertAlmostEqual(partner.risk_total, 0.0)
        self.assertAlmostEqual(partner.risk_remaining_value, 800.0)
        self.assertAlmostEqual(partner.risk_remaining_percentage, 100.0)
        self.assertFalse(partner.risk_exception)

    def test_other_account_amount(self):
        self.move = (
            self.env["account.move"]
            .with_context(default_move_type="entry")
            .create(
                {
                    "journal_id": self.journal_sale.id,
                    "date": self.today,
                    "line_ids": [
                        Command.create(
                            {
                                "name": "Debit line",
                                "partner_id": self.partner.id,
                                "account_id": self.other_account_customer.id,
                                "debit": 100,
                            },
                        ),
                        Command.create(
                            {
                                "name": "Credit line",
                                "partner_id": self.partner.id,
                                "account_id": self.account_sale.id,
                                "credit": 100,
                            },
                        ),
                    ],
                }
            )
        )
        self.move.action_post()
        self.assertAlmostEqual(self.partner.risk_account_amount, 100.0)
        line = self.move.line_ids.filtered(lambda x: x.debit != 0.0)
        line.date_maturity = "2017-01-01"
        self.assertAlmostEqual(self.partner.risk_account_amount, 0.0)
        self.assertAlmostEqual(self.partner.risk_account_amount_unpaid, 100.0)
        line.date_maturity = self.today - relativedelta(days=2)
        self.assertAlmostEqual(self.partner.risk_account_amount, 0.0)
        self.assertAlmostEqual(self.partner.risk_account_amount_unpaid, 100.0)
        line.company_id.invoice_unpaid_margin = 3
        self.assertAlmostEqual(self.partner.risk_account_amount, 100.0)
        self.assertAlmostEqual(self.partner.risk_account_amount_unpaid, 0.0)
        # Test pop vals write
        line.company_id.invoice_unpaid_margin = 3

    def test_recompute_newid(self):
        """Computing risk shouldn't fail if record is a NewId."""
        new = self.env["res.partner"].new({})
        new._compute_risk_account_amount()

    def test_batch_invoice_confirm(self):
        self.invoice.action_post()
        line = self.invoice.line_ids.filtered(lambda x: x.debit != 0.0)
        line.date_maturity = "2017-01-01"
        self.partner.risk_invoice_unpaid_include = True
        self.partner.credit_limit = 100.0
        invoice2 = self.invoice.copy({"partner_id": self.invoice_address.id})
        validate_wiz = (
            self.env["validate.account.move"]
            .with_context(active_model="account.move", active_ids=invoice2.ids)
            .create({})
        )
        with self.assertRaises(UserError):
            invoice2.action_post()
            validate_wiz.validate_move()
        self.assertEqual(invoice2.state, "draft")

    def test_open_risk_pivot_info(self):
        action = self.partner.with_context(
            open_risk_field="risk_invoice_draft"
        ).open_risk_pivot_info()
        self.assertEqual(action["res_model"], "account.move.line")
        self.assertTrue(action["view_id"])
        self.assertTrue(action["domain"])

        action = self.partner.with_context(
            open_risk_field="risk_invoice_open"
        ).open_risk_pivot_info()
        self.assertEqual(action["res_model"], "account.move.line")
        self.assertTrue(action["view_id"])
        self.assertTrue(action["domain"])

        action = self.partner.with_context(
            open_risk_field="risk_invoice_unpaid"
        ).open_risk_pivot_info()
        self.assertEqual(action["res_model"], "account.move.line")
        self.assertTrue(action["view_id"])
        self.assertTrue(action["domain"])

        action = self.partner.with_context(
            open_risk_field="risk_account_amount"
        ).open_risk_pivot_info()
        self.assertEqual(action["res_model"], "account.move.line")
        self.assertTrue(action["view_id"])
        self.assertTrue(action["domain"])

        action = self.partner.with_context(
            open_risk_field="risk_account_amount_unpaid"
        ).open_risk_pivot_info()
        self.assertEqual(action["res_model"], "account.move.line")
        self.assertTrue(action["view_id"])
        self.assertTrue(action["domain"])

    def test_core_credit_limit_disabled(self):
        company = self.env.company
        company.account_use_credit_limit = False
        with Form(self.env["res.config.settings"]) as settings_form:
            settings_form.account_default_credit_limit = 500.0
        settings_form.save().execute()
        self.assertEqual(
            self.env["ir.default"]._get(
                "res.partner", "credit_limit", company_id=company.id
            ),
            500.0,
        )
        partner = self.env["res.partner"].create({"name": "Partner default limit"})
        self.assertEqual(partner.credit_limit, 500.0)
        # Credit limit data of other modules does not depend on the warnings
        self.assertTrue(partner.show_credit_limit)
        # The partner form neither shows nor computes the core receivable
        arch = etree.fromstring(
            self.env["res.partner"].get_view(view_type="form")["arch"]
        )
        self.assertTrue(
            arch.xpath("//page[@name='financial_risk']//field[@name='credit_limit']")
        )
        self.assertFalse(arch.xpath("//field[@name='credit']"))
        self.assertFalse(arch.xpath("//field[@name='days_sales_outstanding']"))
        # The core option tells that the financial risk covers it
        settings_arch = etree.fromstring(
            self.env["res.config.settings"].get_view(view_type="form")["arch"]
        )
        self.assertTrue(
            settings_arch.xpath(
                "//setting[field[@name='account_use_credit_limit']]"
                "/div[@id='financial_risk_core_credit_limit_note']"
            )
        )

    def test_invoice_risk_draft_same_currency(self):
        self.partner.risk_invoice_draft_include = True
        self.invoice.currency_id = self.env.ref("base.USD")
        self.partner.credit_limit = 100.0
        self.assertGreater(self.partner.risk_total, self.partner.credit_limit)
        self.assertTrue(
            self.partner.risk_total, self.invoice.risk_amount_total_currency
        )
        self.assertTrue(
            self.partner.risk_amount_exceeded,
            self.partner.risk_total - self.partner.credit_limit,
        )

    def test_invoice_risk_draft_different_currency(self):
        self.partner.risk_invoice_draft_include = True
        self.invoice.currency_id = self.env.ref("base.EUR")
        self.partner.credit_limit = 100.0
        self.assertGreater(self.partner.risk_total, self.partner.credit_limit)
        self.assertTrue(
            self.partner.risk_total, self.invoice.risk_amount_total_currency
        )
        self.assertTrue(
            self.partner.risk_amount_exceeded,
            self.partner.risk_total - self.partner.credit_limit,
        )

    def _create_company_b_invoice(self):
        company_b = self.env["res.company"].create(
            {
                "name": "Company B financial risk",
                "currency_id": self.env.ref("base.USD").id,
            }
        )
        self.env.user.company_ids |= company_b
        # A customer shared by both companies
        self.partner.company_id = False
        account_customer_b, account_sale_b = self.env["account.account"].create(
            [
                {
                    "name": "Customer B",
                    "code": "XX430B",
                    "account_type": "asset_receivable",
                    "reconcile": True,
                    "company_ids": [Command.set(company_b.ids)],
                },
                {
                    "name": "Sale B",
                    "code": "XX700B",
                    "account_type": "income_other",
                    "company_ids": [Command.set(company_b.ids)],
                },
            ]
        )
        self.partner.with_company(
            company_b
        ).property_account_receivable_id = account_customer_b
        journal_sale_b = self.env["account.journal"].create(
            {
                "name": "Test journal for sale B",
                "type": "sale",
                "code": "TSALB",
                "company_id": company_b.id,
            }
        )
        invoice_b = (
            self.env["account.move"]
            .with_company(company_b)
            .with_context(default_move_type="out_invoice")
            .create(
                {
                    "partner_id": self.partner.id,
                    "journal_id": journal_sale_b.id,
                    "invoice_payment_term_id": False,
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "name": "Test product",
                                "account_id": account_sale_b.id,
                                "price_unit": 500,
                                "quantity": 1,
                                "tax_ids": [],
                            },
                        )
                    ],
                }
            )
        )
        return company_b, invoice_b

    def test_multi_company(self):
        """Risk and limit are those of one company: the active one on the partner
        form, the document one when posting a document."""
        company_b, invoice_b = self._create_company_b_invoice()
        self.partner.write(
            {
                "risk_invoice_open_include": True,
                "risk_account_amount_include": True,
                "credit_limit": 1000.0,
            }
        )
        self.partner.with_company(company_b).credit_limit = 100.0
        invoice_b.with_context(bypass_risk=True).action_post()
        # Main company active with both companies selected
        partner = self.partner.with_context(
            allowed_company_ids=[self.env.company.id, company_b.id]
        )
        self.assertAlmostEqual(partner.risk_invoice_open, 0.0)
        self.assertAlmostEqual(partner.risk_account_amount, 0.0)
        self.assertAlmostEqual(partner.risk_total, 0.0)
        self.assertFalse(partner.risk_exception)
        # Company B active, read in the same transaction
        partner_b = partner.with_company(company_b)
        self.assertAlmostEqual(partner_b.risk_invoice_open, 500.0)
        self.assertAlmostEqual(partner_b.risk_total, 500.0)
        self.assertTrue(partner_b.risk_exception)
        # A company B invoice is checked against company B risk and limit
        invoice_b2 = invoice_b.copy()
        wiz_dic = invoice_b2.with_context(
            allowed_company_ids=[self.env.company.id, company_b.id]
        ).action_post()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(wiz.exception_msg, "Financial risk exceeded.\n")
        # A main company invoice is not, even with company B active
        self.invoice.with_context(
            allowed_company_ids=[company_b.id, self.env.company.id]
        ).action_post()
        self.assertEqual(self.invoice.state, "posted")

    def test_invoice_risk_foreign_currency_amount(self):
        """The residual of the lines is in company currency (USD): converting
        it as if it were in the invoice currency (EUR) gives a wrong risk."""
        eur = self.env.ref("base.EUR")
        (self.env.ref("base.USD") | eur).rate_ids.unlink()
        self.env["res.currency.rate"].create(
            {"currency_id": eur.id, "name": "2024-01-01", "rate": 2.0}
        )
        self.invoice.currency_id = eur
        self.assertEqual(self.partner.risk_currency_id, self.env.ref("base.USD"))
        # 550 EUR at 2 EUR per USD
        self.assertAlmostEqual(self.partner.risk_invoice_draft, 275.0)
        self.invoice._post()
        self.assertAlmostEqual(self.partner.risk_invoice_open, 275.0)
        self.assertAlmostEqual(
            self.partner.risk_invoice_open, self.invoice.risk_amount_total_currency
        )
