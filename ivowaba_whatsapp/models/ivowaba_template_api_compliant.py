# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError
import json
import logging
import re

_logger = logging.getLogger(__name__)


class IvowabaTemplateComponent(models.Model):
    _name = 'ivowaba.template.component'
    _description = 'iVoWaba Template Component'
    _order = 'template_id, sequence, id'

    template_id = fields.Many2one('ivowaba.template', required=True, ondelete='cascade')
    sequence = fields.Integer(default=10)
    component_type = fields.Selection([
        ('HEADER', 'HEADER'),
        ('BODY', 'BODY'),
        ('FOOTER', 'FOOTER'),
        ('BUTTONS', 'BUTTONS'),
        ('CAROUSEL', 'CAROUSEL'),
        ('BUTTON', 'BUTTON'),
    ], required=True, default='BODY')
    format = fields.Char('Format')
    text = fields.Text('Text')
    parameters_json = fields.Json('Parameters JSON')
    buttons_json = fields.Json('Buttons JSON')
    cards_json = fields.Json('Carousel Cards JSON')
    raw_json = fields.Json('Raw JSON')
    param_count = fields.Integer('Parameter Count', compute='_compute_param_count', store=True)

    @api.depends('parameters_json', 'text')
    def _compute_param_count(self):
        for rec in self:
            if isinstance(rec.parameters_json, dict):
                rec.param_count = len(rec.parameters_json.keys())
            elif isinstance(rec.parameters_json, list):
                rec.param_count = len(rec.parameters_json)
            else:
                matches = re.findall(r'\{\{(\d+)\}\}', rec.text or '')
                rec.param_count = len(set(matches))


class IvowabaTemplate(models.Model):
    _inherit = 'ivowaba.template'

    external_template_id = fields.Char('Meta Template ID', readonly=True)
    components_json = fields.Json('Components JSON', readonly=True)
    raw_json = fields.Json('Raw Template JSON', readonly=True)
    component_ids = fields.One2many('ivowaba.template.component', 'template_id', string='Components')

    def _extract_template_param_count(self):
        self.ensure_one()
        max_param = 0
        for comp in self.component_ids.filtered(lambda c: c.component_type in ('HEADER', 'BODY')):
            matches = re.findall(r'\{\{(\d+)\}\}', comp.text or '')
            if matches:
                max_param = max(max_param, max(int(m) for m in matches))
        if not max_param:
            max_param = self.param_count or 0
        return max_param

    def _prepare_default_components(self, record=False):
        """Build IVOWBA send-template-message components.

        Output mengikuti dokumentasi IVOWBA:
        [
          {"type":"body","parameters":[{"type":"text","text":"..."}]},
          {"type":"header","parameters":[{"type":"image","image":{"link":"..."}}]},
          {"type":"button","index":"0","sub_type":"url","parameters":[...]}
        ]
        """
        self.ensure_one()
        if record:
            return self.generate_components(record)

        # kosong tapi tetap valid untuk template tanpa parameter
        return []

    def _component_param_values_from_mapping(self, record, component_type):
        self.ensure_one()
        target_model = record._name.strip()
        mappings = self.env['ivowaba.template.mapping'].search([
            ('template_id', '=', self.id),
            ('model_name', 'ilike', target_model),
        ], order='sequence')
        values = []
        for m in mappings:
            val = None
            if m.field_path:
                val = self._resolve_multi_field(record, m.field_path)
            if not val and m.field_id:
                try:
                    raw = record[m.field_id.name]
                    if hasattr(raw, 'display_name'):
                        val = raw.display_name
                    elif raw:
                        val = raw
                except Exception:
                    val = None
            if not val and m.static_value:
                val = m.static_value
            if not val:
                val = m.fallback_text or '-'
            values.append(str(val).strip())
        return values

    def generate_components(self, record):
        """Generate components yang sesuai struktur IVOWBA dari template hasil sync.

        Mapping yang sudah ada tetap dipakai untuk mengisi parameter BODY secara berurutan.
        Untuk HEADER media/text/button dinamis, bisa isi manual di field Template Components pada message.
        """
        self.ensure_one()
        components = []
        mapped_values = self._component_param_values_from_mapping(record, 'BODY') if record else []

        body_comp = self.component_ids.filtered(lambda c: c.component_type == 'BODY')[:1]
        body_param_count = body_comp.param_count if body_comp else self.param_count
        body_params = []
        for idx in range(body_param_count or len(mapped_values)):
            value = mapped_values[idx] if idx < len(mapped_values) else '-'
            body_params.append({'type': 'text', 'text': value or '-'})
        if body_params:
            components.append({'type': 'body', 'parameters': body_params})

        # HEADER hanya auto-generate kalau TEXT dan ada mapping extra tidak disediakan.
        # Media header harus pakai JSON manual karena butuh link public.
        header_comp = self.component_ids.filtered(lambda c: c.component_type == 'HEADER')[:1]
        if header_comp and (header_comp.format or '').upper() == 'TEXT':
            matches = re.findall(r'\{\{(\d+)\}\}', header_comp.text or '')
            if matches and not any(c.get('type') == 'header' for c in components):
                components.insert(0, {
                    'type': 'header',
                    'parameters': [{'type': 'text', 'text': mapped_values[0] if mapped_values else '-'}]
                })

        return components
