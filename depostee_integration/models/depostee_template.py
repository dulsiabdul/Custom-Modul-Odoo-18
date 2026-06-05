from odoo import models, fields, api, _
import re
from datetime import datetime

class DeposteeTemplate(models.Model):
    _name = 'depostee.template'
    _description = 'Depostee WhatsApp Template'
    _order = 'name'

    name = fields.Char('Template Name', required=True)
    model_id = fields.Many2one('ir.model', string='Target Model', required=True, ondelete='cascade')
    model = fields.Char(related='model_id.model', readonly=True, store=True)
    bot_id = fields.Many2one('depostee.bot', string='Default Bot', required=True, domain="[('authenticated', '=', True)]")
    template_body = fields.Text('Message Body', required=True)
    active = fields.Boolean(default=True)

    def render_template(self, record):
        """Render template dengan nilai field dari record"""
        self.ensure_one()
        text = self.template_body
        
        # Support BOTH {field} and [field] syntax
        placeholders = re.findall(r'[\{\[]([\w.]+)[\}\]]', text)
        
        for ph in placeholders:
            try:
                val = self._get_field_value(record, ph)
                replace_val = self._format_value(val, ph)
                
                # Replace both bracket types
                text = text.replace(f'{{{ph}}}', replace_val)
                text = text.replace(f'[{ph}]', replace_val)
                
            except Exception as e:
                # Keep original placeholder if error
                pass
                
        return text
    
    def _get_field_value(self, record, field_path):
        """Traverse field path (e.g., 'partner_id.name' → record.partner_id.name)"""
        val = record
        for part in field_path.split('.'):
            if not val:
                return None
            
            # Check if field exists
            if part not in val._fields:
                return None
            
            # Get field value
            val = val[part]
            
            # Handle relational fields
            if isinstance(val, models.Model):
                if val:
                    # For many2one, get the record
                    val = val
                else:
                    return None
            # Handle recordsets (one2many, many2many)
            elif isinstance(val, models.BaseModel) and len(val) > 0:
                val = val[0]  # Take first record
        
        return val
    
    def _format_value(self, val, field_path):
        """Format value based on field type"""
        if val is None:
            return f'[{field_path}]'
        
        # Handle model instances (relational fields)
        if isinstance(val, models.Model):
            # Try common name fields
            if hasattr(val, 'name') and val.name:
                return str(val.name)
            elif hasattr(val, 'display_name') and val.display_name:
                return str(val.display_name)
            else:
                return str(val.id)
        
        # Handle date fields
        if isinstance(val, (fields.Date, fields.Datetime)):
            try:
                if isinstance(val, str):
                    dt = datetime.strptime(val, '%Y-%m-%d')
                    return dt.strftime('%Y-%m-%d')
                else:
                    return val.strftime('%Y-%m-%d')
            except:
                return str(val)
        
        # Handle monetary fields (format with thousand separators)
        if field_path in ['amount_total', 'amount_untaxed', 'amount_tax']:
            try:
                return f"{float(val):,.0f}".replace(',', '.')
            except:
                return str(val)
        
        # Default: convert to string
        return str(val) if val else f'[{field_path}]'