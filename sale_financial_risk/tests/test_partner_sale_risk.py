# Copyright 2016-2018 Tecnativa - Carlos Dauden
# Copyright 2026 Tecnativa - Sergio Teruel
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields
from odoo.tests import new_test_user

from odoo.addons.base.tests.common import BaseCommon


class TestPartnerSaleRisk(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.groups_id |= cls.env.ref(
            "account_financial_risk.group_account_financial_risk_manager"
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Partner test", "customer_rank": 1}
        )
        cls.product = cls.env["product.product"].create(
            {
                "sale_ok": True,
                "taxes_id": [],
                "name": "Test Product",
            }
        )
        cls.product.invoice_policy = "order"
        cls.product_pricelist = cls.env["product.pricelist"].create(
            {"name": "pricelist for sale_financial_risk test"}
        )
        cls.main_currency = cls.env.company.currency_id
        cls.EUR = cls.env.ref("base.EUR")
        cls.USD = cls.env.ref("base.USD")
        cls.sale_order = cls.create_sale_order(cls.main_currency, cls.env.company)
        cls.env.user.lang = "en_US"

    @classmethod
    def create_sale_order(cls, currency, company):
        return cls.env["sale.order"].create(
            {
                "partner_id": cls.partner.id,
                "pricelist_id": cls.product_pricelist.id,
                "currency_id": currency.id,
                "company_id": company.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "name": cls.product.name,
                            "product_id": cls.product.id,
                            "product_uom_qty": 1,
                            "product_uom": cls.product.uom_id.id,
                            "price_unit": 115.0,
                            "tax_id": False,
                            "company_id": company.id,
                        },
                    )
                ],
            }
        )

    def test_sale_order(self):
        self.sale_order.action_confirm()
        self.assertAlmostEqual(self.partner.risk_sale_order, 115.0)
        self.assertFalse(self.partner.risk_exception)
        self.partner.risk_sale_order_limit = 99.0
        self.partner.risk_sale_order_include = True
        self.assertTrue(self.partner.risk_exception)
        sale_order2 = self.sale_order.copy()
        wiz_dic = sale_order2.action_confirm()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(wiz.exception_msg, "Financial risk exceeded.\n")
        self.partner.risk_sale_order_limit = 150.0
        wiz_dic = sale_order2.action_confirm()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(
            wiz.exception_msg, "This sale order exceeds the sales orders risk.\n"
        )
        self.partner.risk_sale_order_limit = 0.0
        self.partner.risk_sale_order_include = True
        self.partner.credit_limit = 100.0
        wiz_dic = sale_order2.action_confirm()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(wiz.exception_msg, "Financial risk exceeded.\n")
        self.assertTrue(self.partner.risk_allow_edit)
        wiz.button_continue()
        self.assertAlmostEqual(self.partner.risk_sale_order, 230.0)
        # Create invoice
        invoice = sale_order2._create_invoices()
        res = invoice.action_post()
        wizard = self.env[res["res_model"]].browse(res["res_id"])
        wizard.button_continue()
        self.assertEqual(invoice.state, "posted")
        # Cancel order + invoice with sale user
        sale_user = new_test_user(
            self.env,
            login="test-sale_user",
            groups="sales_team.group_sale_salesman_all_leads",
        )
        res = sale_order2.action_cancel()
        wizard = self.env[res["res_model"]].with_context(**res["context"]).create({})
        wizard = wizard.with_user(sale_user)
        wizard.action_cancel()
        self.assertEqual(sale_order2.state, "cancel")

    def test_sale_order_auto_done(self):
        self.env["ir.config_parameter"].create(
            {"key": "sale.auto_done_setting", "value": "True"}
        )
        self.env["ir.config_parameter"].create(
            {
                "key": "sale_financial_risk.include_risk_sale_order_done",
                "value": "True",
            }
        )
        self.sale_order.action_confirm()
        self.partner.risk_sale_order_include = True
        self.assertAlmostEqual(self.partner.risk_sale_order, 115.0)
        self.assertFalse(self.partner.risk_exception)
        self.partner.risk_sale_order_limit = 99.0
        self.assertTrue(self.partner.risk_exception)
        sale_order2 = self.sale_order.copy()
        wiz_dic = sale_order2.action_confirm()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(wiz.exception_msg, "Financial risk exceeded.\n")
        self.partner.risk_sale_order_limit = 150.0
        wiz_dic = sale_order2.action_confirm()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(
            wiz.exception_msg, "This sale order exceeds the sales orders risk.\n"
        )
        self.partner.risk_sale_order_limit = 0.0
        self.partner.risk_sale_order_include = True
        self.partner.credit_limit = 100.0
        wiz_dic = sale_order2.action_confirm()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(wiz.exception_msg, "Financial risk exceeded.\n")
        self.assertTrue(self.partner.risk_allow_edit)
        wiz.button_continue()
        self.assertAlmostEqual(self.partner.risk_sale_order, 230.0)

    def test_compute_risk_amount(self):
        self.sale_order.action_confirm()
        # Now the amount to be invoiced must 115
        self.assertEqual(self.partner.risk_sale_order, 115.0)
        self.assertFalse(self.partner.risk_exception)
        # If we set a risk_sale_order_limit to 99, risk_exception must be True
        self.partner.risk_sale_order_limit = 99.0
        self.partner.risk_sale_order_include = True
        self.assertTrue(self.partner.risk_exception)
        # If we create and validate an invoice from the sale order then the
        # amount to be invoiced must be 0 and risk_exception must be False
        inv_wiz = (
            self.env["sale.advance.payment.inv"]
            .with_context(**{"active_ids": [self.sale_order.id]})
            .create({})
        )
        inv_wiz.create_invoices()
        self.assertAlmostEqual(self.partner.risk_invoice_draft, 115.0)
        self.assertAlmostEqual(self.partner.risk_sale_order, 0)
        invoice = self.sale_order.invoice_ids
        invoice.with_context(bypass_risk=True).action_post()
        self.assertAlmostEqual(self.partner.risk_sale_order, 0)
        self.assertAlmostEqual(self.partner.risk_invoice_draft, 0.0)
        self.assertAlmostEqual(self.partner.risk_invoice_open, 115.0)
        self.assertFalse(self.partner.risk_exception)
        # After that, if we create and validate a Credit Note from the invoice
        # then the amount to be invoiced must be 100 again
        # and risk_exception must be True
        journal = self.env["account.journal"].search(
            [
                ("type", "=", "sale"),
                ("company_id", "=", self.env.company.id),
            ]
        )
        ref_wiz_obj = self.env["account.move.reversal"].with_context(
            active_model="account.move", active_ids=[invoice.id]
        )
        ref_wiz = ref_wiz_obj.create({"reason": "testing", "journal_id": journal.id})
        res = ref_wiz.reverse_moves()
        self.assertAlmostEqual(self.partner.risk_invoice_draft, -115.0)
        self.assertAlmostEqual(self.partner.risk_sale_order, 115)
        # The way to re-invoice a sale order is creating a refund with
        # modify option and cancel or remove draft invoice
        modify_invoice = invoice.browse(res["res_id"])
        modify_invoice.unlink()
        self.assertAlmostEqual(self.partner.risk_sale_order, 0.0)
        line = self.sale_order.order_line[:1]
        line.product_uom_qty = 0.0
        self.assertAlmostEqual(line.risk_amount, 0.0)
        self.assertAlmostEqual(self.partner.risk_sale_order, 0.0)

    def test_open_risk_pivot_info(self):
        action = self.partner.with_context(
            open_risk_field="risk_sale_order"
        ).open_risk_pivot_info()
        self.assertEqual(action["res_model"], "sale.order.line")
        self.assertTrue(action["view_id"])
        self.assertTrue(action["domain"])

    def test_line_not_invoiced_alone(self):
        """A line that is only invoiced with other lines, as a delivery or a
        discount, has no risk when the rest of the order has none."""
        discount_product = self.env["product.product"].create(
            {"name": "Discount", "type": "service", "taxes_id": []}
        )
        self.env.company.sale_discount_product_id = discount_product
        # Price kept when the quantity changes
        self.product.list_price = 115.0
        discount_vals = {
            "product_id": discount_product.id,
            "product_uom_qty": 1,
            "price_unit": -15.0,
            "tax_id": False,
        }
        self.sale_order.order_line = [(0, 0, discount_vals)]
        self.sale_order.action_confirm()
        self.assertAlmostEqual(self.partner.risk_sale_order, 100.0)
        # The customer finally does not want the product
        product_line = self.sale_order.order_line.filtered(
            lambda line: line.product_id == self.product
        )
        product_line.product_uom_qty = 0.0
        self.assertAlmostEqual(self.partner.risk_sale_order, 0.0)
        # The customer wants it again
        product_line.product_uom_qty = 1.0
        self.assertAlmostEqual(self.partner.risk_sale_order, 100.0)
        product_line.product_uom_qty = 0.0
        # An order with only such lines is invoiced, so it has risk
        order = self.env["sale.order"].create(
            {"partner_id": self.partner.id, "order_line": [(0, 0, discount_vals)]}
        )
        order.action_confirm()
        self.assertAlmostEqual(self.partner.risk_sale_order, -15.0)

    def test_manual_currency_risk_not_exceeded(self):
        if self.env.company.currency_id == self.EUR:
            self.product_pricelist.currency_id = self.USD
            currency = self.USD
        else:
            self.product_pricelist.currency_id = self.EUR
            currency = self.EUR
        self.partner.write(
            {
                "risk_sale_order_limit": 99,
                "credit_limit": 99,
                "risk_sale_order_include": True,
                "credit_currency": "manual",
                "manual_credit_currency_id": self.main_currency.id,
            }
        )
        self.env["res.currency.rate"].create(
            {
                "currency_id": self.main_currency.id,
                "name": fields.Date.today(),
                "rate": 0.5,
                "company_id": self.env.company.id,
            }
        )
        sale_order = self.create_sale_order(currency=currency, company=self.env.company)
        result = sale_order.action_confirm()

        # Limit not exceeded
        self.assertEqual(result, True)

    def test_manual_currency_risk_exceeded(self):
        if self.env.company.currency_id == self.EUR:
            self.product_pricelist.currency_id = self.USD
            currency = self.USD
        else:
            self.product_pricelist.currency_id = self.EUR
            currency = self.EUR
        self.partner.write(
            {
                "risk_sale_order_limit": 99,
                "credit_limit": 99,
                "risk_sale_order_include": True,
                "credit_currency": "manual",
                "manual_credit_currency_id": self.main_currency.id,
            }
        )
        self.env["res.currency.rate"].create(
            {
                "currency_id": self.main_currency.id,
                "name": fields.Date.today(),
                "rate": 2.0,
                "company_id": self.env.company.id,
            }
        )
        sale_order = self.create_sale_order(currency=currency, company=self.env.company)
        result = sale_order.action_confirm()

        # Limit exceeded
        self.assertNotEqual(result, True)
        self.assertEqual(result["res_model"], "partner.risk.exceeded.wiz")

    def test_manual_currency_risk_sale_order(self):
        """The partner risk converts the sales orders risk once."""
        risk_currency = self.USD if self.main_currency == self.EUR else self.EUR
        risk_currency.rate_ids.unlink()
        self.env["res.currency.rate"].create(
            {
                "currency_id": risk_currency.id,
                "name": fields.Date.today(),
                "rate": 2.0,
                "company_id": self.env.company.id,
            }
        )
        self.partner.write(
            {"credit_currency": "manual", "manual_credit_currency_id": risk_currency.id}
        )
        self.sale_order.action_confirm()
        line = self.sale_order.order_line
        self.assertEqual(line.company_currency_id, self.main_currency)
        self.assertAlmostEqual(line.risk_amount, 115.0)
        self.assertEqual(self.partner.risk_currency_id, risk_currency)
        self.assertAlmostEqual(self.partner.risk_sale_order, 230.0)

    def test_sale_order_multi_company(self):
        """The order is checked against the risk and limit of its company,
        whatever company is active."""
        main_company = self.env.company
        company_b = self.env["res.company"].create(
            {"name": "Company B financial risk", "currency_id": self.main_currency.id}
        )
        self.env.user.company_ids |= company_b
        self.product_pricelist.company_id = False
        self.partner.write({"risk_sale_order_include": True, "credit_limit": 1000.0})
        self.partner.with_company(company_b).credit_limit = 100.0
        self.sale_order.action_confirm()
        partner = self.partner.with_context(
            allowed_company_ids=[main_company.id, company_b.id]
        )
        self.assertAlmostEqual(partner.risk_sale_order, 115.0)
        self.assertAlmostEqual(partner.with_company(company_b).risk_sale_order, 0.0)
        # Company B order with the main company active
        order_b = self.create_sale_order(self.main_currency, company_b)
        wiz_dic = order_b.with_context(
            allowed_company_ids=[main_company.id, company_b.id]
        ).action_confirm()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(
            wiz.exception_msg, "This sale order exceeds the financial risk.\n"
        )
        # Main company order with company B active
        order_main = self.sale_order.copy()
        order_main.with_context(
            allowed_company_ids=[company_b.id, main_company.id]
        ).action_confirm()
        self.assertEqual(order_main.state, "sale")

    def test_sale_order_salesperson_without_commercial_partner_access(self):
        """A salesperson restricted to their own customers confirms an order
        for their delivery address whose commercial partner belongs to
        another salesperson."""
        salesman = new_test_user(
            self.env,
            login="test-own-salesman",
            groups="sales_team.group_sale_salesman",
        )
        self.env["ir.rule"].create(
            {
                "name": "Own customers only",
                "model_id": self.env.ref("base.model_res_partner").id,
                "domain_force": "['|', ('user_id', '=', user.id),"
                " ('id', '=', user.partner_id.id)]",
                "groups": [(4, self.env.ref("sales_team.group_sale_salesman").id)],
            }
        )
        other_salesman = new_test_user(self.env, login="test-other-salesman")
        self.partner.write(
            {
                "is_company": True,
                "user_id": other_salesman.id,
                "risk_sale_order_include": True,
                "credit_limit": 1000.0,
            }
        )
        delivery = self.env["res.partner"].create(
            {
                "name": "Delivery address test",
                "type": "delivery",
                "parent_id": self.partner.id,
                "user_id": salesman.id,
            }
        )
        self.assertFalse(self.partner.with_user(salesman).has_access("read"))
        order_vals = {
            "partner_id": delivery.id,
            "order_line": [
                (0, 0, {"product_id": self.product.id, "price_unit": 115.0})
            ],
        }
        order = self.env["sale.order"].with_user(salesman).create(order_vals)
        self.assertEqual(order.partner_invoice_id, self.partner)
        # Confirmed from the form, in a new request
        self.env.invalidate_all()
        order.action_confirm()
        self.assertEqual(order.state, "sale")
        self.partner.credit_limit = 100.0
        order2 = self.env["sale.order"].with_user(salesman).create(order_vals)
        self.env.invalidate_all()
        wiz_dic = order2.action_confirm()
        wiz = self.env[wiz_dic["res_model"]].browse(wiz_dic["res_id"])
        self.assertEqual(wiz.partner_id, self.partner)
        self.assertEqual(wiz.exception_msg, "Financial risk exceeded.\n")
