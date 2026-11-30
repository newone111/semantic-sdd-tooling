/**
 * Script to initialize notification settings in the database
 * Run this after adding notification settings to ensure they exist
 */

const mongoose = require('mongoose');

// MongoDB connection
const MONGO_URI = process.env.MONGO_URI || 'mongodb://chat-mongodb:27017/LibreChat';

// SystemSetting schema (simplified for this script)
const systemSettingSchema = new mongoose.Schema(
  {
    setting_id: {
      type: String,
      required: true,
      unique: true,
      maxlength: 64,
    },
    category: {
      type: String,
      required: true,
      maxlength: 50,
      index: true,
    },
    setting_key: {
      type: String,
      required: true,
      maxlength: 100,
    },
    setting_value: {
      type: mongoose.Schema.Types.Mixed,
      required: true,
    },
    value_type: {
      type: String,
      enum: ['string', 'number', 'boolean', 'object', 'array'],
      default: 'string',
    },
    description: {
      type: String,
      default: null,
    },
    is_public: {
      type: Boolean,
      default: false,
    },
    updated_by: {
      type: String,
      ref: 'User',
      default: null,
    },
  },
  {
    timestamps: { createdAt: 'created_at', updatedAt: 'updated_at' },
  },
);

// Notification settings to initialize
const notificationSettings = [
  {
    setting_id: 'notifications_email_enabled',
    category: 'notifications',
    setting_key: 'email_enabled',
    setting_value: false,
    value_type: 'boolean',
    description: 'Enable email notifications',
    is_public: false,
  },
  {
    setting_id: 'notifications_email_server',
    category: 'notifications',
    setting_key: 'email_server',
    setting_value: '',
    value_type: 'string',
    description: 'SMTP server hostname',
    is_public: false,
  },
  {
    setting_id: 'notifications_email_port',
    category: 'notifications',
    setting_key: 'email_port',
    setting_value: 587,
    value_type: 'number',
    description: 'SMTP server port',
    is_public: false,
  },
  {
    setting_id: 'notifications_email_username',
    category: 'notifications',
    setting_key: 'email_username',
    setting_value: '',
    value_type: 'string',
    description: 'SMTP username',
    is_public: false,
  },
  {
    setting_id: 'notifications_email_password_encrypted',
    category: 'notifications',
    setting_key: 'email_password_encrypted',
    setting_value: '',
    value_type: 'string',
    description: 'SMTP password (encrypted)',
    is_public: false,
  },
  {
    setting_id: 'notifications_email_from',
    category: 'notifications',
    setting_key: 'email_from',
    setting_value: 'noreply@librechat.ai',
    value_type: 'string',
    description: 'From email address',
    is_public: false,
  },
  {
    setting_id: 'notifications_email_tls',
    category: 'notifications',
    setting_key: 'email_tls',
    setting_value: true,
    value_type: 'boolean',
    description: 'Use TLS for email',
    is_public: false,
  },
  {
    setting_id: 'notifications_webhook_enabled',
    category: 'notifications',
    setting_key: 'webhook_enabled',
    setting_value: false,
    value_type: 'boolean',
    description: 'Enable webhook notifications',
    is_public: false,
  },
  {
    setting_id: 'notifications_webhook_url',
    category: 'notifications',
    setting_key: 'webhook_url',
    setting_value: '',
    value_type: 'string',
    description: 'Webhook URL for notifications',
    is_public: false,
  },
  {
    setting_id: 'notifications_webhook_secret_encrypted',
    category: 'notifications',
    setting_key: 'webhook_secret_encrypted',
    setting_value: '',
    value_type: 'string',
    description: 'Webhook secret for signature verification (encrypted)',
    is_public: false,
  },
  {
    setting_id: 'notifications_in_app_enabled',
    category: 'notifications',
    setting_key: 'in_app_enabled',
    setting_value: true,
    value_type: 'boolean',
    description: 'Enable in-app notifications',
    is_public: true,
  },
  {
    setting_id: 'notifications_notify_on',
    category: 'notifications',
    setting_key: 'notify_on',
    setting_value: ['task_completed', 'error', 'mention'],
    value_type: 'array',
    description: 'Event types to notify on',
    is_public: false,
  },
];

async function initNotificationSettings() {
  try {
    console.log('Connecting to MongoDB...');
    await mongoose.connect(MONGO_URI);
    console.log('Connected to MongoDB');

    const SystemSetting = mongoose.model('SystemSetting', systemSettingSchema);

    let created = 0;
    let updated = 0;

    for (const settingData of notificationSettings) {
      const existing = await SystemSetting.findOne({ setting_id: settingData.setting_id });

      if (!existing) {
        const setting = new SystemSetting(settingData);
        await setting.save();
        console.log(`Created: ${settingData.setting_id}`);
        created++;
      } else {
        // Update if value changed
        if (JSON.stringify(existing.setting_value) !== JSON.stringify(settingData.setting_value)) {
          existing.setting_value = settingData.setting_value;
          existing.description = settingData.description;
          await existing.save();
          console.log(`Updated: ${settingData.setting_id}`);
          updated++;
        } else {
          console.log(`Exists: ${settingData.setting_id}`);
        }
      }
    }

    console.log(`\nNotification settings initialization complete:`);
    console.log(`  Created: ${created}`);
    console.log(`  Updated: ${updated}`);
    console.log(`  Total: ${notificationSettings.length}`);

    // Verify settings
    const allSettings = await SystemSetting.find({ category: 'notifications' });
    console.log(`\nVerification: Found ${allSettings.length} notification settings in database`);

    await mongoose.disconnect();
    console.log('Disconnected from MongoDB');
  } catch (error) {
    console.error('Error initializing notification settings:', error);
    process.exit(1);
  }
}

// Run the script
initNotificationSettings();
