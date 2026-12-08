function verSitioLang(lang)
{
	document.main.langSite.value = lang;
	process('home',0);
}
 
  
 

function checkFormPasswordUser()
{
	if(isEmpty(document.getElementById('new_password').value) || isEmpty(document.getElementById('new_repassword').value))
	{
		showAlert('Both boxes must be key value');
		document.main.new_password.focus();
		return false;
	}
	else
	{
		if(hasEmpty(document.getElementById('new_password').value)  || hasEmpty(document.getElementById('new_repassword').value))
		{
			showAlert('The password can not contain spaces');
			document.main.new_password.focus();
			return false;
		}		
		if(document.getElementById('new_password').value != document.getElementById('new_repassword').value)
		{
			showAlert('Both boxes must be the same password');
			document.main.new_password.focus();
			return false;
		}
		else
		{
			if(document.getElementById('new_password').value.length < 6)
			{
				showAlert('The password entered must be at least 6 characters');
				document.main.new_password.focus();
				return false;
			}
		}
		if(document.getElementById('new_password').value == document.getElementById('new_username').value)
		{
			showAlert('The user name and password can not be equal');
			document.main.new_password.focus();
			return false;
		}		
	}	
	return true;	
}
